"""Check the fuel-v1.2 layouts against exact boundary traces in two engines."""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from integration.stack_pass import check as stack

MAX = (1 << 63) - 1
PACKED_MAX = (1 << 31) - 1
COMPACT_V2 = "join-span-compact-v2"
LAYOUTS = tuple(layout for layout in stack.JOIN_LAYOUTS if layout != COMPACT_V2)


def balance(value):
    return stack.returns('(get "probe_fuel")', ("i64", value))


def inspect_balance(name, product):
    # Test observer only. The instrumentation ABI appends diagnostics directly
    # after the fuel global, including when original globals are present.
    text = stack.print_wasm(f"{name}-metered", product)
    diagnostics = re.search(r'\(export "__moonwasm_trap_code" \(global (\d+)\)\)', text)
    assert diagnostics is not None
    fuel_index = int(diagnostics[1]) - 1
    text = re.sub(r'^  \(@custom "fuelguard\.instrumented"[^\n]*\n', "", text, flags=re.M)
    end = text.rfind("\n)")
    assert end >= 0
    return stack.compile_wat(f"{name}-observer", text[:end] +
                             f'\n  (export "probe_fuel" (global {fuel_index}))' + text[end:])


def paired(name, source, checks, *, fuel=MAX, units=100000, depth=128, flags=()):
    for layout in LAYOUTS:
        stack.CODEGEN = layout
        label = f"{name}-{layout}"
        product, _ = stack.instrument(label, source, units, depth, fuel, flags)
        stack.run(label, inspect_balance(label, product), *checks)


def exit_paths():
    source = stack.compile_wat("branches", """(module
      (func (export "go") (param i32) (result i32)
        block i32.const 17 local.get 0 br_if 1 drop end i32.const 3)
      (func (export "early") (param i32) (result i32)
        local.get 0 if i32.const 23 return end i32.const 5)
      (func (export "table_exit") (param i32) (result i32)
        block (result i32) i32.const 19 local.get 0 br_table 1 0 end
        i32.const 1 i32.add))""")
    paired("branch-root", source, (
        stack.returns(stack.invoke("go", 1), ("i32", 17)), balance(6),
        stack.returns(stack.invoke("go", 0), ("i32", 3)), balance(0),
    ), fuel=10)
    paired("explicit-return", source, (
        stack.returns(stack.invoke("early", 1), ("i32", 23)), balance(6),
        stack.returns(stack.invoke("early", 0), ("i32", 5)), balance(3),
    ), fuel=10)
    paired("branch-table-root", source, (
        stack.returns(stack.invoke("table_exit", 0), ("i32", 19)), balance(7),
        stack.returns(stack.invoke("table_exit", 1), ("i32", 20)), balance(0),
    ), fuel=12)


def trap_and_dynamic():
    source = stack.compile_wat("division", """(module
      (func (export "go") (param i32) (result i32)
        local.get 0 if (result i32) i32.const 1 i32.const 0 i32.div_s
        else i32.const 42 end))""")
    paired("native-trap-prepay", source, (
        stack.trap_check(stack.invoke("go", 1), 0, 0, "integer divide by zero"), balance(2),
    ), fuel=10)
    paired("first-unpaid-prefix", source, (
        stack.trap_check(stack.invoke("go", 1), 1, 6), balance(1),
    ), fuel=5)
    source = stack.compile_wat("bulk-callee", """(module (memory 1 1)
      (func $fill i32.const 0 i32.const 65 i32.const 1 memory.fill)
      (func (export "go") (param i32) (result i32)
        local.get 0 if call $fill end i32.const 42))""")
    flags = ("--max-memory-pages", 1)
    paired("after-dynamic-call-exact", source, (
        stack.returns(stack.invoke("go", 1), ("i32", 42)), balance(0),
    ), fuel=14, flags=flags)
    paired("after-dynamic-call-low", source, (
        stack.trap_check(stack.invoke("go", 1), 1, 9), balance(0),
    ), fuel=13, flags=flags)
    paired("dynamic-callee-low", source, (
        stack.trap_check(stack.invoke("go", 1), 1, 4), balance(0),
    ), fuel=12, flags=flags)


def stack_boundaries():
    source = stack.compile_wat("call-chain", """(module
      (func $leaf (result i32) i32.const 42)
      (func $middle (result i32) call $leaf)
      (func (export "go") (result i32) call $middle))""")
    _, costs = stack.instrument("shared-costs", source)
    exact = sum(costs[index] for index in range(3))
    invoke = stack.invoke("go")
    paired("exact-stack-and-fuel", source, (stack.returns(invoke, ("i32", 42)), balance(0)),
           fuel=7, units=exact, depth=3)
    for name, units, depth, code, site, remaining in (
        ("leaf-stack-first", exact - 1, 2, 4, 2, 1),
        ("leaf-depth", exact, 2, 5, 2, 1),
        ("nonleaf-stack-first", costs[2] + costs[1] - 1, 1, 4, 4, 4),
        ("nonleaf-depth", costs[2] + costs[1], 1, 5, 4, 4),
    ):
        paired(name, source, (stack.trap_check(invoke, code, site), balance(remaining)),
               fuel=7, units=units, depth=depth)
    for bound in (PACKED_MAX, PACKED_MAX + 1, MAX):
        paired(f"counter-width-{bound}", source, (
            stack.returns(invoke, ("i32", 42)), balance(MAX - 7),
            stack.returns(invoke, ("i32", 42)), balance(MAX - 14),
        ), units=bound, depth=bound)


def indirect():
    source = stack.compile_wat("indirect", """(module
      (type $sig (func (result i32)))
      (table 1 1 funcref)
      (func $target (type $sig) i32.const 41)
      (elem (i32.const 0) func $target)
      (func (export "go") (param i32) (result i32)
        local.get 0 if (result i32) i32.const 0 call_indirect (type $sig)
        else i32.const 50 end))""")
    paired("indirect-wrapper", source, (
        stack.returns(stack.invoke("go", 1), ("i32", 41)), balance(3),
        stack.returns(stack.invoke("go", 0), ("i32", 50)), balance(0),
    ), fuel=12, depth=2, flags=("--max-table-elements", 1))


def import_reentry():
    source = stack.compile_wat("reentry", """(module
      (import "bridge" "tick" (func $tick))
      (func (export "nested") nop nop)
      (func (export "go") (param i32) (result i32)
        local.get 0 if call $tick end i32.const 42))""")
    bridge = """(module $bridge
      (type $thunk (func))
      (table (export "slots") 1 funcref)
      (func (export "tick") i32.const 0 call_indirect (type $thunk)))
    (register "bridge" $bridge)"""
    connect = """(register "guest" $guest)
    (module
      (import "bridge" "slots" (table 1 funcref))
      (import "guest" "nested" (func $nested))
      (elem (i32.const 0) func $nested))"""
    for layout in LAYOUTS:
        stack.CODEGEN = layout
        for budget, depth in ((7, 3), (8, 3), (8, 2)):
            label = f"reentry-{layout}-{budget}-{depth}"
            product, _ = stack.instrument(label, source, units=100000, depth=depth, fuel=budget,
                                          flags=("--allow-import", "bridge.tick"))
            observer = inspect_balance(label, product)
            guest = stack.wast_module(observer).replace("(module binary", "(module $guest binary", 1)
            if depth == 2 or budget == 7:
                code, site, remaining = (5, 1, 3) if depth == 2 else (1, 8, 0)
                suffix = ('(assert_trap (invoke $guest "go" (i32.const 1)) "unreachable")\n'
                          f'(assert_return (get $guest "__moonwasm_trap_code") (i32.const {code}))\n'
                          f'(assert_return (get $guest "__moonwasm_trap_site") (i32.const {site}))')
            else:
                remaining = 0
                suffix = '(assert_return (invoke $guest "go" (i32.const 1)) (i32.const 42))'
            checks = suffix + f'\n(assert_return (get $guest "probe_fuel") (i64.const {remaining}))'
            stack.wast(label, "\n".join([bridge, guest, connect, checks]), checks.count("(assert_"))


def cold_call_graph():
    source = stack.compile_wat("cold-call-graph", """(module
      (type $void (func))
      (table 1 1 funcref)
      (elem (i32.const 0) funcref (ref.func $indirect))
      (func $hot (export "hot")
        loop call $direct i32.const 0 call_indirect (type $void) end)
      (func $direct nop)
      (func $indirect nop)
      (func $cold (export "cold") nop))""")
    stack.CODEGEN = "join-span-compact"
    product, _ = stack.instrument("cold-call-graph-compact", source, flags=("--max-table-elements", 1))
    wat = stack.print_wasm("cold-call-graph-compact", product)
    # Four originals, followed by replay (4) and then the shared charge (5).
    # A ref.func element reachable from the loop must stay inline too.
    before_cold, cold = wat.split("(func $cold", 1)
    cold = cold.split("\n  (func", 1)[0]
    assert not re.search(r"^\s+call 5$", before_cold, re.MULTILINE), wat
    assert re.search(r"^\s+call 5$", cold, re.MULTILINE), wat
    stack.run("cold-call-graph", product, stack.returns(stack.invoke("hot")), stack.returns(stack.invoke("cold")))


def checked_stack_bound():
    source = stack.compile_wat("checked-stack-source", f"""(module
      (func $small (result i32) i32.const 7)
      (func $wide (result i32) (local {"i64 " * 24}) i32.const 4)
      (func $mid (result i32) call $small)
      (func (export "same_scope") (result i32)
        call $wide drop
        call $small drop
        call $mid)
      (func (export "one_arm") (param i32) (result i32)
        local.get 0 if call $wide drop end
        call $mid))""")
    for layout in ("join-span-compact", COMPACT_V2):
        stack.CODEGEN = layout
        _, caps = stack.instrument(f"checked-stack-audit-{layout}", source, 100000, 4)
        assert max(caps[0], caps[2]) <= caps[1] < caps[2] + caps[0]
        go = stack.invoke("same_scope")
        exact = caps[3] + caps[2] + caps[0]
        for name, units, depth, expected in (
            ("exact", exact, 3, stack.returns(go, ("i32", 7))),
            ("first-units", caps[3] + caps[1] - 1, 3, stack.trap_check(go, 4, 5)),
            ("nested-units", caps[3] + caps[1], 3, stack.trap_check(go, 4, 3)),
            ("nested-depth", exact, 2, stack.trap_check(go, 5, 3)),
            ("skipped-arm", caps[4] + caps[2] - 1, 3,
             stack.trap_check(stack.invoke("one_arm", 0), 4, 15)),
        ):
            label = f"checked-stack-{name}-{layout}"
            product, _ = stack.instrument(label, source, units, depth)
            stack.run(label, product, expected)


def main():
    global LAYOUTS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--include-compact-v2", action="store_true")
    opts = parser.parse_args()
    if opts.include_compact_v2:
        LAYOUTS = (*LAYOUTS, COMPACT_V2)
    stack.OUT = stack.runtime.OUT = opts.out.resolve()
    stack.OUT.mkdir(parents=True)
    stack.build_instrument("build-fuel-cache-tests")
    for check in (exit_paths, trap_and_dynamic, stack_boundaries, indirect, import_reentry, cold_call_graph):
        check()
    if opts.include_compact_v2:
        checked_stack_bound()
    from integration.fuel_cache import oracle_cases
    oracle_cases.run(LAYOUTS)


if __name__ == "__main__":
    main()
