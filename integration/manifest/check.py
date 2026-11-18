"""Verify S14's CLI, manifest bytes and diagnostic coordinates in both engines."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from integration.stack_pass import check as stack

runtime = stack.runtime
FLAGS = (
    "--profile", "production-v1", "--cost-model", "fuel-v1",
    "--fuel", stack.MAX, "--max-stack-units", 10000, "--max-call-depth", 1,
    "--max-memory-pages", 1, "--max-table-elements", 1,
    "--allow-import", "spectest.print_i32", "--allow-import", "spectest.global_i32",
)
STAGES = ["FuelPass", "GrowthPass", "StackPass"]


def instrument(name, source, flags=FLAGS, *, error=None, report=True):
    wasm = OUT / f"{name}.wasm"
    manifest = OUT / f"{name}.json"
    args = ["moonrun", TOOL, source, "-o", wasm, *flags]
    if report:
        args.extend(["--report", manifest])
    summary = runtime.run(f"cli-{name}", args, lambda code, out, _err:
                          code == (2 if error else 0) and (error is None or error in out))
    if error:
        assert not wasm.exists() and not manifest.exists()
        return
    runtime.run(f"validate-{name}", ["wasm-tools", "validate", wasm], runtime.ok)
    runtime.artifact(name, wasm)
    if not report:
        return wasm
    runtime.artifact(f"{name}-manifest", manifest)
    doc = json.loads(manifest.read_bytes())
    assert doc["input_sha256"] == runtime.sha256(source)
    assert doc["output_sha256"] == runtime.sha256(wasm)
    assert "passes: " + ", ".join(doc["passes"]) in summary
    assert not {"time", "timestamp", "status", "test_result"} & doc.keys()
    return wasm, manifest, doc


def site(sites, id_, function, ordinal, opcode):
    assert sites[id_] == {
        "id": id_, "function_index": function, "kind": "instruction",
        "first_ordinal": ordinal, "last_ordinal": ordinal, "opcode": opcode,
    }


def check_sites(wasm, doc):
    details = doc["instrumentation"]
    sites = {item["id"]: item for item in details["sites"]}
    assert [item["id"] for item in details["sites"]] == list(range(1, 12))
    assert sites[1] == {"id": 1, "function_index": 0, "kind": "entry"}
    assert sites[5] == {"id": 5, "function_index": 2, "kind": "entry"}
    site(sites, 7, 2, 1, "if")
    site(sites, 9, 2, 3, "memory.grow")
    site(sites, 11, 2, 5, "call")
    stack.run("growth-site", wasm, stack.trap_check(stack.invoke("go", 1), 2, 9))
    stack.run("depth-site", wasm, stack.trap_check(stack.invoke("go", 0), 5, 11))


def check_appended(source, wasm, details):
    def read_u32(data, pos):
        value = 0
        for shift in range(0, 32, 7):
            byte = data[pos]
            pos += 1
            value |= (byte & 0x7f) << shift
            if byte < 0x80:
                return value, pos
        raise AssertionError("invalid section length or count")

    def section_counts(path):
        data = path.read_bytes()
        pos, counts = 8, {}
        while pos < len(data):
            section = data[pos]
            size, start = read_u32(data, pos + 1)
            if section in (1, 3, 6):
                counts[section] = read_u32(data, start)[0]
            pos = start + size
        return counts

    before, after = section_counts(source), section_counts(wasm)
    appended = details["appended"]
    for key, section, imports in (("types", 1, 0), ("functions", 3, 1), ("globals", 6, 1)):
        count = before.get(section, 0)
        assert appended[key] == {"first_index": count + imports, "count": after[section] - count}
    assert appended["exports"] == ["__moonwasm_trap_code", "__moonwasm_trap_site"]
    assert appended["custom_sections"] == ["fuelguard.instrumented"]


def check_table_sites():
    source = stack.compile_wat("indirect-source", """(module
      (type $sig (func (result i32)))
      (type $mv (func (param i32) (result i32 i64)))
      (table 1 1 funcref)
      (elem (i32.const 0) $leaf)
      (func $leaf (type $sig) i32.const 42)
      (func $boot nop)
      (start $boot)
      (func (export "go") (type $sig) i32.const 0 call_indirect (type $sig))
      (func $mv_fn (type $mv) local.get 0 i64.const 7))""")
    flags = (*FLAGS[:10], "--max-table-elements", 1)
    wasm, _, doc = instrument("indirect", source, flags)
    details = doc["instrumentation"]
    features = details["features"]
    assert features["has_start"] and features["has_multi_value_signature"]
    # S25: SIMD valtypes are refused, so declared types never include v128.
    assert "v128" not in set(features["declared_value_types"])
    assert features["tables"] == [{"element_type": "funcref", "fixed_size": True}]
    sites = {item["id"]: item for item in details["sites"]}
    assert sites[2] == {"id": 2, "function_index": 1, "kind": "entry"}
    site(sites, 6, 2, 1, "call_indirect")
    stack.run("indirect-site", wasm, stack.trap_check(stack.invoke("go"), 5, 6))

    source = stack.compile_wat("table-grow-source", """(module
      (table 1 externref)
      (func (export "go") (result i32) ref.null extern i32.const 1 table.grow 0))""")
    wasm, _, doc = instrument("table-grow", source, flags)
    details = doc["instrumentation"]
    assert details["features"]["tables"] == [{"element_type": "externref", "fixed_size": False}]
    site({item["id"]: item for item in details["sites"]}, 4, 0, 2, "table.grow")
    stack.run("table-grow-site", wasm, stack.trap_check(stack.invoke("go"), 3, 4))


def main():
    global OUT, TOOL
    base = runtime.ROOT / "_build/s14"
    base.mkdir(parents=True, exist_ok=True)
    OUT = Path(tempfile.mkdtemp(dir=base, prefix="run-"))
    runtime.OUT = stack.OUT = OUT
    TOOL = runtime.ROOT / "_build/wasm/debug/build/cmd/instrument/instrument.wasm"
    runtime.run("build-tool", ["moon", "build", "--target", "wasm", "cmd/instrument"],
                runtime.ok, timeout=180)
    for tool, version in runtime.VERSIONS.items():
        runtime.run(f"version-{tool}", [tool, "--version"],
                    lambda code, out, _err: code == 0 and version in out)
    version = runtime.run("version-instrument", ["moonrun", "--", TOOL, "--version"], runtime.ok)
    source = stack.compile_wat("original", """(module
      (import "spectest" "print_i32" (func $print (param i32)))
      (import "spectest" "global_i32" (global i32))
      (memory 1) (table 1 externref)
      (export "host" (func $print))
      (func $leaf (param i32) (result i32) local.get 0 i32.const 0 i32.add)
      (func (export "go") (param i32) (result i32)
        local.get 0
        if (result i32) i32.const 1 memory.grow
        else i32.const 0 call $leaf end))""")

    runs = [instrument(f"same-{i}", source) for i in range(3)]
    wasm, manifest, doc = runs[0]
    for other_wasm, other_manifest, _ in runs[1:]:
        assert other_wasm.read_bytes() == wasm.read_bytes()
        assert other_manifest.read_bytes() == manifest.read_bytes()
    assert instrument("without-report", source, report=False).read_bytes() == wasm.read_bytes()
    reordered = FLAGS[:-4] + FLAGS[-2:] + FLAGS[-4:-2] + FLAGS[-2:]
    _, reordered_report, _ = instrument("reordered-imports", source, reordered)
    assert reordered_report.read_bytes() == manifest.read_bytes()
    assert doc["tool_version"] == version and doc["schema"] == "fuelguard-manifest-v1"
    assert doc["passes"] == STAGES
    details = doc["instrumentation"]
    assert [details[key] for key in ("profile", "fuel_model", "stack_model", "growth_model",
                                     "diagnostics_abi", "codegen")] == [
        "production-v1", "fuel-v1", "stack-v1", "growth-v1", "diagnostics-v1",
        "inline-per-instruction-v1",
    ]
    config = details["config"].copy()
    allowed = config.pop("allowed_imports")
    assert sorted((entry["module"], entry["name"]) for entry in allowed) == [
        ("spectest", "global_i32"), ("spectest", "print_i32"),
    ]
    assert config == {
        "fuel": str(stack.MAX), "max_stack_units": "10000", "max_call_depth": "1",
        "max_memory_pages": 1, "max_table_elements": 1,
    }
    assert details["features"]["memory_count"] == details["features"]["table_count"] == 1
    assert "memory.grow" in details["features"]["function_body_opcodes"]
    check_appended(source, wasm, details)
    check_sites(wasm, doc)

    low_fuel = FLAGS[:5] + (1,) + FLAGS[6:]
    low, _, low_doc = instrument("low-fuel", source, low_fuel)
    assert low_doc["instrumentation"]["sites"] == details["sites"]
    stack.run("fuel-site", low, stack.trap_check(stack.invoke("go", 1), 1, 7))
    low_stack = FLAGS[:7] + (1,) + FLAGS[8:]
    low, _, _ = instrument("low-stack", source, low_stack)
    stack.run("entry-site", low, stack.trap_check(stack.invoke("go", 1), 4, 5))

    instrument("unknown-model", source, FLAGS[:3] + ("fuel-v2",) + FLAGS[4:], error="unknown --cost-model")
    instrument("unknown-profile", source, ("--profile", "production-v2", *FLAGS[2:]), error="unknown --profile")
    instrument("unknown-option", source, (*FLAGS, "--mystery"), error="unknown option")
    instrument("missing-report-value", source, (*FLAGS, "--report"), error="missing value for --report", report=False)
    instrument("report-option-value", source, (*FLAGS, "--report", "-bogus"),
               error="missing value for --report", report=False)
    instrument("duplicate-report", source, (*FLAGS, "--report", OUT / "extra.json"), error="duplicate --report")
    instrument("report-conflict", source, (*FLAGS, "--report", OUT / "report-conflict.wasm"),
               error="--report must differ", report=False)
    instrument("missing-memory", source, FLAGS[:10] + FLAGS[12:], error="requires --max-memory-pages")
    instrument("missing-table", source, FLAGS[:12] + FLAGS[14:], error="requires --max-table-elements")
    instrument("duplicate-model", source, (*FLAGS, "--cost-model", "fuel-v1"), error="duplicate --cost-model")
    instrument("ambiguous-import", source, (*FLAGS, "--allow-import", "a.b.c"), error="ambiguous allow-import")
    instrument("reinstrument", wasm, error="FuelGuard marker")

    hyphen_import = stack.compile_wat("hyphen-import", '(module (import "--env" "fn" (func)))')
    _, _, hyphen = instrument("allow-hyphen-import", hyphen_import,
                              (*FLAGS[:10], "--allow-import", "--env.fn"))
    assert hyphen["instrumentation"]["config"]["allowed_imports"] == [
        {"module": "--env", "name": "fn"},
    ]

    _, _, compat = instrument("fuel-growth", source, ("--profile", "fuel-growth-v1", *FLAGS[2:6], *FLAGS[10:]))
    assert compat["passes"] == STAGES[:2]
    assert compat["instrumentation"]["config"]["max_call_depth"] is None
    assert all(item["kind"] == "instruction" for item in compat["instrumentation"]["sites"])
    minimal = stack.compile_wat("minimal", "(module)")
    _, _, legacy = instrument("legacy", minimal, ("--profile", "legacy", "--fuel", 10))
    assert legacy["passes"] == STAGES[:2] and legacy["instrumentation"]["stack_model"] is None

    zero_source = stack.compile_wat("zero-source", '(module (memory 0) (table 0 0 funcref))')
    for option, other in (("--max-memory-pages", "--max-table-elements"),
                          ("--max-table-elements", "--max-memory-pages")):
        instrument(f"sign-only{option}", zero_source, (*FLAGS[:10], option, "-", other, 0),
                   error=f"missing value for {option}")
    _, _, zero = instrument("zero-limits", zero_source,
                            (*FLAGS[:10], "--max-memory-pages", 0, "--max-table-elements", 0))
    assert zero["instrumentation"]["config"]["max_memory_pages"] == 0
    assert zero["instrumentation"]["config"]["max_table_elements"] == 0
    check_table_sites()
    print("S14 manifest and diagnostic checks passed", flush=True)


if __name__ == "__main__":
    main()
