"""Exercise the source-derived span oracle against the v1.2 layouts."""

import copy
from functools import partial
from itertools import chain, cycle
import json
import re

from integration.fuel_cache import check as cache
from integration.fuel_oracle.join import DYNAMIC, Effect, MAX, Op, evaluate, spans
from integration.p1 import check as layouts
from integration.stack_pass import check as stack

runtime = stack.runtime


def flat(wat):
    """One source instruction per line. Immediates are irrelevant to pricing."""
    return tuple(Op(line.split()[0]) for line in wat.splitlines() if line.strip())


def plan_rows(plan):
    return [{"first_site": span[0][0], "length": len(span)} for span in plan]


def test_case(selected_layouts, name, source, plan, path, budget, invoke, expected=(), effects=None,
              native_message=None, trace=False, flags=(), memory_pages=1, audit=None,
              repetitions=1):
    wanted = evaluate(budget, plan, path, effects)
    artifacts = []
    for codegen in selected_layouts:
        product, doc, rows = layouts.build(
            source, codegen, name, budget, flags, memory_pages=memory_pages)
        details = doc["instrumentation"]
        assert details["fuel_model"] == "fuel-v1.2"
        assert details["fuel_spans"] == plan_rows(plan), (name, details["fuel_spans"], plan_rows(plan))
        if wanted.failure == "native":
            assert native_message is not None
            outcome = stack.trap_check(invoke, 0, 0, native_message)
        elif wanted.failure:
            outcome = stack.trap_check(invoke, wanted.failure, wanted.site)
        else:
            outcome = stack.returns(invoke, *expected)
        last_write = int(wanted.output.split()[-1]) if wanted.output else 0
        side_effects = (stack.returns('(get "trace")', ("i32", last_write)),) if trace else ()
        label = f"{name}-{codegen}"
        observer = cache.inspect_balance(label, product)
        checks = (outcome, cache.balance(wanted.remaining), *side_effects)
        script = "\n".join((stack.wast_module(observer), *checks))
        stack.wast(label, "\n".join([script] * repetitions),
                   repetitions * sum(check.count("(assert_") for check in checks))
        artifacts.append((product, doc, rows))
    baseline = artifacts[0][1]["instrumentation"]
    for _, doc, _ in artifacts[1:]:
        for key in ("sites", "fuel_spans", "config", "stack_model", "diagnostics_abi"):
            assert baseline[key] == doc["instrumentation"][key], (name, key)
    if audit:
        audit(artifacts)


def barriers(test_case):
    wat = """
        i32.const 0
        i32.const 7
        i32.store
        i32.const 0
        i32.load
        global.set $trace
        call $leaf
        i32.const 18
        local.get 0
        i32.div_s
        drop
        local.get 0
    """
    source = stack.compile_wat("oracle-barrier-source", f"""(module
      (memory 1)
      (global $trace (export "trace") (mut i32) (i32.const 0))
      (func $leaf nop)
      (func (export "go") (param i32) (result i32)
        {wat} if nop end i32.const 42))""")
    plan = spans((Op("nop"),), 1) + spans(
        (*flat(wat), Op("if", (Op("nop"),)), Op("i32.const")), 3)
    first, last = tuple(range(3, 16)), (16, 17)
    effects = {8: Effect(output="7"), 9: Effect(callee=(1,))}
    cost = sum(op.weight for _, op in plan[1])
    stack.run("oracle-barrier-original", source,
              stack.returns(stack.invoke("go", 2), ("i32", 42)),
              stack.trap_check(stack.invoke("go", 0), 0, 0, "integer divide by zero").splitlines()[0])
    for budget in range(1, cost):
        test_case(f"barrier-unpaid-{budget}", source, plan, first, budget,
                  stack.invoke("go", 2), effects=effects, trace=True)
    for budget in (cost, cost + 2, cost + 3, cost + 4, MAX):
        test_case(f"barrier-return-{budget}", source, plan, first + last, budget,
                  stack.invoke("go", 2), (("i32", 42),), effects, trace=True)
    test_case("barrier-native-prepaid-suffix", source, plan, first, cost + 1,
              stack.invoke("go", 0), effects={**effects, 12: Effect(native=True)},
              native_message="integer divide by zero", trace=True)

    linear = "nop\n" * 18 + "i32.const 7\nglobal.set $trace\ni32.const 42"
    source = stack.compile_wat("oracle-length-cap-source", f"""(module
      (global $trace (export "trace") (mut i32) (i32.const 0))
      (func (export "go") (result i32) {linear}))""")
    plan = spans(flat(linear), 2)
    for budget in (18, 19, 20, 21, 22, MAX):
        test_case(f"span-length-cap-{budget}", source, plan, range(2, 23), budget,
                  stack.invoke("go"), (("i32", 42),), {21: Effect(output="7")}, trace=True)


def structural(selected_layouts=cache.LAYOUTS):
    exercise = partial(test_case, selected_layouts)
    dead_block = stack.compile_wat(
        "dead-block-lexical-source", '(module (func (export "go") block return nop end nop))')
    body = (Op("block", (Op("return"), Op("nop"))), Op("nop"))
    exercise("dead-block-lexical", dead_block, spans(body, 2), (2, 3), 3, stack.invoke("go"))

    for joined in (True, False):
        # Changing return to nop gives the continuation a second predecessor.
        then = "return" if joined else "nop"
        name = "unique-fallthrough" if joined else "multiple-predecessors"
        source = stack.compile_wat(f"{name}-source", f"""(module
          (global $trace (export "trace") (mut i32) (i32.const 0))
          (func (export "go") (param i32)
            local.get 0 if {then} else i32.const 17 global.set $trace end nop nop))""")
        plan = spans((Op("local.get"), Op("if", (Op(then),), (Op("i32.const"), Op("global.set"))),
                      Op("nop"), Op("nop")), 2)
        exercise(name, source, plan, (2, 3, 5, 6, 7, 8), 6, stack.invoke("go", 0),
                  effects={6: Effect(output="17")}, trace=True, repetitions=20)

    dead = stack.compile_wat("dead-then-tail-source", """(module
      (global $trace (export "trace") (mut i32) (i32.const 0))
      (func (export "go") (param i32)
        local.get 0 if return nop else i32.const 7 global.set $trace end nop))""")
    plan = spans((Op("local.get"), Op("if", (Op("return"), Op("nop")), (Op("i32.const"), Op("global.set"))),
                  Op("nop")), 2)
    exercise("dead-then-tail", dead, plan, (2, 3, 6, 7, 8), 5,
              stack.invoke("go", 0), effects={7: Effect(output="7")}, trace=True, repetitions=20)

    for label, then, then_ops, first_else in (
        ("dead-branch-exit", "block return br 0 end nop",
         (Op("block", (Op("return"), Op("br", labels=(0,)))), Op("nop")), 8),
        ("dead-conditional-fallthrough", "return i32.const 0 br_if 1",
         (Op("return"), Op("i32.const"), Op("br_if", labels=(1,))), 7),
    ):
        dead = stack.compile_wat(f"{label}-source", f"""(module
          (global $trace (export "trace") (mut i32) (i32.const 0))
          (func (export "go") (param i32)
            local.get 0 if {then} else i32.const 7 global.set $trace end nop))""")
        plan = spans((Op("local.get"), Op("if", then_ops, (Op("i32.const"), Op("global.set"))),
                      Op("nop")), 2)
        exercise(label, dead, plan, (2, 3, *range(first_else, first_else + 3)), 5,
                  stack.invoke("go", 0), effects={first_else + 1: Effect(output="7")},
                  trace=True, repetitions=20)

    loop = """local.get 0
        i32.eqz
        br_if 1
        local.get 0
        i32.const 1
        i32.sub
        local.set 0
        br 0"""
    ops = list(flat(loop))
    ops[2] = Op("br_if", labels=(1,))
    ops[-1] = Op("br", labels=(0,))
    plan = spans((Op("block", (Op("loop", tuple(ops)),)), Op("i32.const")), 2)
    source = stack.compile_wat("oracle-loop-source", f"""(module
      (func (export "go") (param i32) (result i32)
        block loop {loop} end end i32.const 42))""")
    for iterations in (2, 40):
        path = (2, 3) + tuple(range(4, 12)) * iterations + (4, 5, 6, 12)
        total = 6 + 8 * iterations
        for budget in (total - 1, total, total + 1, MAX):
            exercise(f"loop-backedge-{iterations}-{budget}", source, plan, path, budget,
                      stack.invoke("go", iterations), (("i32", 42),), repetitions=20)

    source = stack.compile_wat(
        "oracle-infinite-source", '(module (func (export "go") loop nop br 0 end))')
    plan = spans((Op("loop", (Op("nop"), Op("br", labels=(0,)))),), 2)
    exercise("loop-only-fuel-terminates", source, plan, chain((2,), cycle((3, 4))), 20,
              stack.invoke("go"), repetitions=20)

    source = stack.compile_wat("oracle-br-table-source", """(module
      (func (export "go") (param i32) (result i32)
        block (result i32)
          block (result i32) i32.const 19 local.get 0 br_table 1 0 end
          i32.const 1 i32.add
        end))""")
    inner = Op("block", (Op("i32.const"), Op("local.get"), Op("br_table", labels=(1, 0))))
    plan = spans((Op("block", (inner, Op("i32.const"), Op("i32.add"))),), 2)
    for branch, path, value in ((0, tuple(range(2, 7)), 19), (1, tuple(range(2, 9)), 20)):
        exercise(f"br-table-target-{branch}", source, plan, path, 9, stack.invoke("go", branch),
                  (("i32", value),), repetitions=20)


def dynamic(test_case):
    memory = "(memory 1 2) (data $data \"ab\")"
    table = "(table 1 2 externref) (elem $elem externref (ref.null extern))"
    for op, immediate, operands in (
        ("memory.copy", "", ("local.get 1", "i32.const 0")),
        ("memory.fill", "", ("local.get 1", "i32.const 7")),
        ("memory.init", " $data", ("local.get 1", "i32.const 0")),
        ("memory.grow", "", ()),
        ("table.copy", "", ("local.get 1", "i32.const 0")),
        ("table.fill", "", ("local.get 1", "ref.null extern")),
        ("table.init", " $elem", ("local.get 1", "i32.const 0")),
        ("table.grow", "", ("ref.null extern",)),
    ):
        base, rate, resource = DYNAMIC[op]
        operand_wat = "\n".join(("i32.const 17", "global.set $trace", *operands, "local.get 0"))
        tail = ("drop\n" if resource else "") + "i32.const 23\nglobal.set $trace"
        source = stack.compile_wat(f"{op}-source", f"""(module
          {table if op.startswith("table.") else memory}
          (global $trace (export "trace") (mut i32) (i32.const 0))
          (func (export "go") (param i32 i32)
            {operand_wat} {op}{immediate} {tail}))""")
        plan = spans((*flat(operand_wat), Op(op), *flat(tail)), 2)
        assert tuple(len(span) for span in plan) == (len(operands) + 3, 1, len(flat(tail)))
        site = plan[1][0][0]
        path = tuple(site for span in plan for site, _ in span)
        prefix = len(operands) + 4
        total = prefix + base + rate + 3 + bool(resource)
        variants = [(total - 1, 1, 0, False), (total, 1, 0, False),
                    (total + 1, 1, 0, False), (prefix + base, 0, 0, False),
                    (MAX, 1, 0, False)]
        if resource:
            variants += [(prefix + base - 1, -1, 0, False),
                         (prefix + base, -1, 0, False), (MAX, -1, 0, False)]
        else:
            bad_index = 65536 if op.startswith("memory.") else 1
            variants += [(prefix + base, 1, bad_index, True),
                         (prefix + base + rate, 1, bad_index, True),
                         (total, -1, 0, True), (MAX, -1, 0, True)]
        for index, (budget, count, dest, native) in enumerate(variants):
            test_case(f"dynamic-{op}-{index}", source, plan, path, budget,
                      stack.invoke("go", count, dest),
                      effects={3: Effect(output="17 "),
                               site: Effect(count=count, current=1, limit=2, native=native),
                               path[-1]: Effect(output="23")},
                      native_message=("out of bounds table access" if op.startswith("table.")
                                      else "out of bounds memory access"),
                      trace=True, memory_pages=2, flags=("--max-table-elements", 2))


def metadata(test_case, selected_layouts):
    source = stack.compile_wat("span-manifest-source", """(module
      (func (export "go") (param i32)
        local.get 0 if nop else nop end nop))""")
    plan = spans((Op("local.get"), Op("if", (Op("nop"),), (Op("nop"),)), Op("nop")), 2)

    def audit(artifacts):
        _, baseline, old_rows = artifacts[0]
        original_caps = [row[-1] for row in old_rows]
        assert [row[-1] for row in artifacts[1][2]] == original_caps
        # The compact layouts insert the shared charge before the wrapper.
        for _, _, rows in artifacts[2:]:
            assert [row[-1] for row in rows] == [*original_caps[:2], 64, *original_caps[2:]]
        original = re.compile(r"stack function=0 .*?locals=(\d+).*? A=(\d+) C=(\d+)")
        for (product, doc, _), locals_expected in zip(
                artifacts, (int(layout == "join-span-cached") for layout in selected_layouts), strict=True):
            summary = runtime.OUT / f"build-cache-local-audit-{product.stem.removeprefix('cache-local-audit-')}.stdout"
            locals_, actual, budget = map(int, original.search(summary.read_text()).groups())
            assert locals_ == locals_expected and 0 < actual <= budget
            opposite = artifacts[1][1] if doc == baseline else baseline
            for label, update in (
                ("empty", {"fuel_spans": []}),
                ("both-empty", {"sites": [], "fuel_spans": []}),
                ("split", {"fuel_spans": [
                    {"first_site": site, "length": 1} for site in range(2, 7)]}),
                ("wrong-functions", {"sites": [
                    {**site, "function_index": site["function_index"] + 1}
                    for site in doc["instrumentation"]["sites"]]}),
                ("gap", {"fuel_spans": [{"first_site": 3, "length": 1}]}),
                ("fractional", {"fuel_spans": [{"first_site": 2, "length": 1.5}]}),
                ("other-layout", {"codegen": opposite["instrumentation"]["codegen"]}),
                ("other-model", {"fuel_model": "fuel-v1"}),
            ):
                invalid = copy.deepcopy(doc)
                invalid["instrumentation"].update(update)
                report = runtime.OUT / f"{product.stem}-{label}.json"
                report.write_text(json.dumps(invalid), encoding="utf-8")
                runtime.run(f"reject-{report.stem}", ["moonrun", stack.TOOL, "verify", product,
                            "--report", report], lambda rc, out, err: rc == 2)

    test_case("cache-local-audit", source, plan, (2, 3, 4, 6), 4, stack.invoke("go", 1), audit=audit)
    empty = stack.compile_wat("empty-span-source", '(module (func (export "go")))')
    test_case("legit-empty-span-manifest", empty, (), (), 1, stack.invoke("go"))


def run(selected_layouts):
    exercise = partial(test_case, selected_layouts)
    barriers(exercise)
    structural(selected_layouts)
    dynamic(exercise)
    metadata(exercise, selected_layouts)
