"""Check P0/P1/P2 budget, manifest and stack invariants on identical inputs."""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from integration.stack_pass import check as stack

runtime = stack.runtime
LAYOUTS = {"p0": "inline-per-instruction-v1", "p1": "p1-helper-v1",
           "p2": "p2-hybrid-loop-inline-sites21-v1", "p2-prefix": "p2-prefix-exact-v1"}
JOIN_LAYOUTS = {"join-span": "join-span-debit-first-v1",
                "join-span-cached": "join-span-packed-cache-v1",
                "join-span-compact": "join-span-compact-v1",
                "join-span-compact-v2": "join-span-compact-v2"}
TRACE = """(module
  (memory 1 1)
  (global $trace (export "trace") (mut i32) (i32.const 0))
  (func (export "fill") (param i32)
    i32.const 71 global.set $trace
    i32.const 0 i32.const 65 local.get 0 memory.fill)
  (func (export "read") (result i32) i32.const 0 i32.load8_u))"""
PREFIX = fr"""(module
  (import "wasi_snapshot_preview1" "fd_write" (func $write (param i32 i32 i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (data (i32.const 0) "\08\00\00\00\06\00\00\00ready\0a")
  (func (export "_start")
    i32.const 1 i32.const 0 i32.const 1 i32.const 16 call $write drop
    {"nop " * 15}))"""


def build(source, layout, label, fuel, flags=(), *, memory_pages=1, units=100000, depth=2):
    target = runtime.OUT / f"{label}-{layout}.wasm"
    manifest = target.with_suffix(".json")
    summary = runtime.run(f"build-{label}-{layout}", [
        "moonrun", stack.TOOL, source, "-o", target, "--report", manifest,
        "--codegen", layout, "--fuel", fuel,
        "--max-stack-units", units, "--max-call-depth", depth,
        "--max-memory-pages", memory_pages, "--stack-layout", *flags,
    ], runtime.ok)
    runtime.run(f"validate-{label}-{layout}", ["wasm-tools", "validate", target], runtime.ok)
    runtime.run(f"verify-{label}-{layout}", [
        "moonrun", stack.TOOL, "verify", target, "--report", manifest], runtime.ok)
    doc = json.loads(manifest.read_bytes())
    assert doc["input_sha256"] == runtime.sha256(source)
    assert doc["output_sha256"] == runtime.sha256(target)
    assert doc["instrumentation"]["codegen"] == (LAYOUTS | JOIN_LAYOUTS)[layout]
    rows = [tuple(map(int, items)) for items in re.findall(
        r"stack function=(\d+).*? auxiliary=(\d+).*? A=(\d+) C=(\d+)", summary)]
    assert rows and all(actual <= common for _, _, actual, common in rows)
    return target, doc, rows


def compare(source, label, fuel, flags=(), *, memory_pages=1):
    builds = [build(source, layout, label, fuel, flags, memory_pages=memory_pages) for layout in LAYOUTS]
    reference = builds[0][1]["instrumentation"]
    for _, doc, _ in builds[1:]:
        for field in ("fuel_model", "stack_model", "growth_model", "diagnostics_abi", "config", "sites"):
            assert reference[field] == doc["instrumentation"][field], field
    count = reference["appended"]["functions"]["first_index"]
    assert all([row[-1] for row in entry[2][:count]] ==
               [row[-1] for row in builds[0][2][:count]] for entry in builds)
    return builds


def check_bulk():
    source = stack.compile_wat("bulk-source", TRACE)
    for fuel, length, expected in [(9, 1, (1, 7)), (10, 1, (1, 7)), (11, 1, None),
                                   (12, 1, None), (10, 0, None), (11, -1, (1, 7))]:
        label = f"bulk-{fuel}-{length}"
        builds = compare(source, label, fuel)
        _, b, c, _ = builds
        # Two original functions; P1 appends one private helper before wrappers.
        assert b[2][2][1] == 0 and b[2][2][2] == 13, b[2]
        assert b[2][0][1] == b[2][2][2], b[2]
        assert c[2][0][1] == 0
        invocation = stack.invoke("fill", length)
        check = stack.trap_check(invocation, *expected) if expected else stack.returns(invocation)
        trace = stack.returns('(get "trace")', ("i32", 71))
        for layout, entry in zip(LAYOUTS, builds, strict=True):
            stack.run(f"{label}-{layout}", entry[0], check, trace)


def check_prefix():
    source = stack.compile_wat("prefix-source", PREFIX)
    flags = ("--allow-import", "wasi_snapshot_preview1.fd_write")
    # Four constants, call, drop and 15 nops give 21 sites and cost 23.
    for fuel in (22, 23, 24):
        builds = compare(source, f"prefix-{fuel}", fuel, flags)
        assert builds[2][2][1][1] == 13
        for engine in ("wasmoon", "wasmtime"):
            for layout, entry in zip(LAYOUTS, builds, strict=True):
                ok = fuel >= 23
                name = f"{engine}-prefix-{fuel}-{layout}"
                runtime.run(name, runtime.invoke(engine, entry[0]),
                            lambda rc, out, err: out == "ready" and
                            ((rc == 0 and not err) if ok else
                             (rc != 0 and "unreachable" in err.lower())))
                assert (runtime.OUT / f"{name}.stdout").read_bytes() == b"ready\n"
    return builds


def check_marker(builds):
    for (variant, version), (product, doc, _) in zip(LAYOUTS.items(), builds, strict=True):
        for other, other_version in LAYOUTS.items():
            if version == other_version:
                continue
            doc["instrumentation"]["codegen"] = other_version
            sidecar = runtime.OUT / f"wrong-{variant}-{other}.json"
            sidecar.write_text(json.dumps(doc), encoding="utf-8")
            runtime.run(f"reject-pair-{variant}-{other}", [
                "moonrun", stack.TOOL, "verify", product, "--report", sidecar],
                lambda rc, out, _err: rc == 2 and "marker" in out)
        doc["instrumentation"]["codegen"] = "p2-future"
        sidecar = runtime.OUT / f"unknown-{variant}.json"
        sidecar.write_text(json.dumps(doc), encoding="utf-8")
        runtime.run(f"reject-unknown-layout-{variant}", [
            "moonrun", stack.TOOL, "verify", product, "--report", sidecar],
            lambda rc, out, _err: rc == 2 and "incomplete manifest" in out)


def check_mixed():
    source = stack.compile_wat("mixed-source", f"""(module
      (memory 1 1)
      (func (export "below") {"nop " * 20})
      (func (export "exact") {"nop " * 21})
      (func (export "loop") loop {"nop " * 20} end)
      (func (export "grow") (result i32) i32.const 1 memory.grow)
      (func (export "fill") {"nop " * 17} i32.const 0 i32.const 65 i32.const 1 memory.fill))""")
    for fuel in (20, 21, 22, 24, 25, 26, 72, 73, 74):
        label = f"mixed-{fuel}"
        builds = compare(source, label, fuel, memory_pages=2)
        _, _, rows = builds[2]
        # Below cutoff and loop at cutoff, then shared at cutoff, nested
        # Growth -> charge, and a shared bulk function with dynamic locals.
        assert [row[1] for row in rows[:7]] == [0, 13, 0, rows[6][2], 13, 0, 13], rows
        for layout, (product, doc, _) in zip(LAYOUTS, builds, strict=True):
            cases = (("below", 20), ("exact", 21), ("loop", 21), ("grow", 73), ("fill", 25))
            for index, (name, exact) in enumerate(cases):
                invoke = stack.invoke(name)
                if fuel >= exact:
                    check = stack.returns(invoke, *((("i32", -1),) if name == "grow" else ()))
                else:
                    sites = [site["id"] for site in doc["instrumentation"]["sites"]
                             if site["function_index"] == index and site["kind"] == "instruction"]
                    position = (len(sites) - 1 if name == "grow" else min(fuel, len(sites) - 1))
                    check = stack.trap_check(invoke, 1, sites[position])
                stack.run(f"{label}-{layout}-{name}", product, check)
    for layout in ("p2", "p2-prefix"):
        hashes = []
        for rep in range(3):
            product, _, _ = build(source, layout, f"determinism-{rep}", 73, memory_pages=2)
            hashes.append(tuple(runtime.sha256(path) for path in (product, product.with_suffix(".json"))))
        assert hashes[0] == hashes[1] == hashes[2], hashes


def check_mixed_references():
    source = stack.compile_wat("mixed-references-source", f"""(module
      (type $result (func (result i32)))
      (import "spectest" "print" (func))
      (table 2 2 funcref)
      (global $ready (mut i32) (i32.const 0))
      (func $boot (export "boot") i32.const 17 global.set $ready)
      (func $read (type $result) {"nop " * 20} global.get $ready)
      (func $constant (type $result) i32.const 33)
      (func (export "read") (param i32) (result i32)
        local.get 0 call_indirect (type $result))
      (elem (i32.const 0) func $read $constant)
      (start $boot))""")
    flags = ("--max-table-elements", 2, "--allow-import", "spectest.print")
    checks = (stack.returns(stack.invoke("read", 0), ("i32", 17)),
              stack.returns(stack.invoke("read", 1), ("i32", 33)),
              stack.returns(stack.invoke("boot")))
    stack.run("mixed-references-original", source, *checks)
    builds = compare(source, "mixed-references", 1000, flags)
    # The existing layouts account for the indirect wrapper at the caller.
    # The prefix layout takes the maximum of its 16-unit failure helper and
    # the 13-unit wrapper, which cannot be live together at this caller.
    assert [rows[4][1] for _, _, rows in builds] == [13, 13, 13, 16]
    assert builds[3][2][5][2] == 16
    assert [row[1] for row in builds[2][2][:5]] == [0, 0, 13, 0, 13]
    for layout, (product, _, _) in zip(LAYOUTS, builds, strict=True):
        printed = stack.print_wasm(f"mixed-references-{layout}", product)
        first_wrapper = 5 + int(layout != "p0")
        assert f"(start {first_wrapper})" in printed
        assert f'(export "boot" (func {first_wrapper}))' in printed
        assert f'(export "read" (func {first_wrapper + 3}))' in printed
        assert re.search(rf"\(elem .*i32.const 0\) func {first_wrapper + 1} {first_wrapper + 2}\)", printed)
        stack.run(f"mixed-references-run-{layout}", product, *checks)


def check_prefix_failure():
    source = stack.compile_wat("prefix-failure-source", """(module
      (global $trace (export "trace") (mut i32) (i32.const 0))
      (func (export "run")
        i32.const 71 global.set $trace
        i32.const 0 i32.const 8 i32.add global.set $trace))""")
    # Site 1 is entry. The remaining sites charge 1, 2, 1, 1, 1, 2.
    for fuel, failure_site, trace in [(1, 3, 0), (2, 3, 0), (3, 4, 71),
                                      (4, 5, 71), (5, 6, 71), (6, 7, 71),
                                      (7, 7, 71), (8, None, 8), (9, None, 8)]:
        label = f"prefix-failure-{fuel}"
        builds = compare(source, label, fuel)
        invoke = stack.invoke("run")
        check = (stack.returns(invoke) if failure_site is None
                 else stack.trap_check(invoke, 1, failure_site))
        for layout, (product, _, _) in zip(LAYOUTS, builds, strict=True):
            stack.run(f"{label}-{layout}", product, check,
                      stack.returns('(get "trace")', ("i32", trace)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    runtime.OUT = stack.OUT = options.out.resolve()
    runtime.OUT.mkdir(parents=True)
    stack.build_instrument("build-cli")
    check_bulk()
    check_marker(check_prefix())
    check_mixed()
    check_mixed_references()
    check_prefix_failure()
    print("All layouts passed audited cost, prefix, metadata and deterministic output checks")


if __name__ == "__main__":
    main()
