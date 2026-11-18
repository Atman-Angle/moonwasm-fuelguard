"""Benchmark the frozen tuning split on Linux."""
import argparse
import json
import os
import platform
import random
import re
import resource
import shutil
import signal
import subprocess
import time
from pathlib import Path

from dataset import BENCH, MANIFEST, ROOT, build_scale, check_start, sha256, write_json

VARIANTS = ("original", "fuel", "p0")
P1_VARIANTS = ("original", "p0", "p1")
S20_VARIANTS = ("original", "fuel", "p0", "p1", "p2")
PREFIX_VARIANTS = ("original", "p2", "p2-prefix")
PREFIX_PILOT_SAMPLES = 30
CODEGEN = {"p0": "inline-per-instruction-v1", "p1": "p1-helper-v1",
           "p2": "p2-hybrid-loop-inline-sites21-v1", "p2-prefix": "p2-prefix-exact-v1"}
ENGINES = ("wasmoon", "wasmtime")
ORIGINAL_BUILD_STAGES = (
    "read", "preflight", "decode", "input_policy", "validate_input", "input_limits",
    "module_index", "meter_site_analysis", "rewrite_plan", "fuel_rewrite",
    "validate_fuel", "growth_rewrite", "validate_growth", "stack_rewrite",
    "validate_stack", "audit_and_marker", "validate_pipeline_output", "result",
    "validate_before_encode", "encode", "write",
)
AUDIT_STAGES = ("audit_references", "audit_validate_source", "audit_validate_output",
                "audit_stack_layout", "artifact_marker")
S18_BUILD_STAGES = (*ORIGINAL_BUILD_STAGES[:15], *AUDIT_STAGES, *ORIGINAL_BUILD_STAGES[16:])
BUILD_STAGES = (*S18_BUILD_STAGES[:9], "fuel_state", "validate_fuel_state", *S18_BUILD_STAGES[9:])
FUEL_STAGES = tuple(phase for phase in BUILD_STAGES if phase not in
                    ("stack_rewrite", "validate_stack", *AUDIT_STAGES))
DATASET_SHA256 = "de53b10ea85e3d714112fe46873135f563a58fa870b65bc40665b5efff37faa7"
FUEL = "9223372036854775807"
FD_WRITE = "wasi_snapshot_preview1.fd_write"


class Run:
    def __init__(self, out):
        self.out = out
        out.mkdir(parents=True)
        self.commands = out / "commands.jsonl"

    def command(self, label, argv, *, cwd=ROOT, timeout=900):
        args = list(map(str, argv))
        print(label, flush=True)
        stdout = self.out / (label + ".stdout")
        stderr = self.out / (label + ".stderr")
        with stdout.open("wb") as out, stderr.open("wb") as err:
            start = time.monotonic_ns()
            proc = subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=err, start_new_session=True)

            def limit(_signal, _frame):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

            previous = signal.signal(signal.SIGALRM, limit)
            signal.alarm(timeout)
            try:
                _, status, usage = os.wait4(proc.pid, 0)
                elapsed = time.monotonic_ns() - start
            except BaseException:
                limit(None, None)
                proc.wait()
                raise
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, previous)
            proc.returncode = os.waitstatus_to_exitcode(status)
        row = dict(argv=args, cwd=str(cwd), status=proc.returncode, pid=proc.pid,
                   wall_ns=elapsed, peak_rss_kib=usage.ru_maxrss,
                   minor_faults=usage.ru_minflt, major_faults=usage.ru_majflt,
                   voluntary_switches=usage.ru_nvcsw, involuntary_switches=usage.ru_nivcsw,
                   stdout=stdout.name, stderr=stderr.name)
        with self.commands.open("a", encoding="utf-8") as log:
            log.write(json.dumps(row) + "\n")
        if proc.returncode != 0:
            raise RuntimeError(f"{label} exited {proc.returncode}, see {stdout} and {stderr}")
        return stdout.read_text(encoding="utf-8"), row


def read_dataset():
    if sha256(MANIFEST) != DATASET_SHA256:
        raise ValueError("requires the S18 frozen dataset manifest")
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if data["schema"] != "fuelguard-bench-dataset-v1":
        raise ValueError("unexpected dataset")
    seen = set()
    for case in data["entries"]:
        if case["sha256"] in seen:
            raise ValueError(f"repeated module across dataset: {case['id']}")
        seen.add(case["sha256"])
        if case["kind"] != "build":
            source = ROOT / case["path"]
            if source.stat().st_size != case["bytes"] or sha256(source) != case["sha256"]:
                raise ValueError(f"input changed: {case['id']}")
    return data


def lock_run(run, data, binaries, lib, host_record, smoke, append_of, build_only, variants, cells):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("benchmark requires Linux x86_64")
    host = json.loads(host_record.read_bytes())
    if host["ac"] is not True or "381b4222-f694-41f0-9685-ff5bb260df2e" not in host["scheme"]:
        raise ValueError("run requires AC power and the frozen balanced power scheme")
    os.sched_setaffinity(0, {data["sampling"]["cpu"]})
    _, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (8388608, hard))
    for name, argv in (("moon", ["moon", "version"]),
                       ("wasm-tools", ["wasm-tools", "--version"])):
        stdout, _ = run.command("version-" + name, argv)
        if stdout.strip() != data["toolchain"][name]:
            raise RuntimeError(f"unfrozen tool version: {name}")
    tools = {}
    for name in ("gcc", "moon", "moonc", "moonrun", "wasm-tools", "wasmtime"):
        path = Path(shutil.which(name)).resolve()
        stdout, _ = run.command("identify-" + name, [path, "-v" if name == "moonc" else "--version"])
        tools[name] = {"sha256": sha256(path), "version": stdout.strip(), "path": str(path)}
    if not tools["wasmtime"]["version"].startswith("wasmtime 50.0.0 "):
        raise RuntimeError("requires Wasmtime 50.0.0")
    evidence_files = [path for path in ROOT.rglob("*") if path.is_file()
                      and set(path.relative_to(ROOT).parts).isdisjoint(
                          {".git", "_build", ".mooncakes", "__pycache__", "evidence"})
                      and path.suffix in {".mbt", ".mbti", ".c", ".py", ".pkg", ".mod", ".work"}]
    source = {path.relative_to(ROOT).as_posix(): sha256(path) for path in sorted(evidence_files)}
    head, _ = run.command("git-head", ["git", "rev-parse", "HEAD"])
    shutil.copyfile(MANIFEST, run.out / "dataset.json")
    write_json(run.out / "environment.json", dict(
        head=head.strip(), source=source, dataset_sha256=sha256(MANIFEST), smoke=smoke, build_only=build_only,
        variants=variants, cells=sorted(cells) if cells else None, append_of=sha256(append_of / "environment.json") if append_of else None,
        tools=tools, binaries={name: sha256(binary) for name, binary in binaries.items()},
        wasmtime_lib_sha256=sha256(lib), uname=platform.uname()._asdict(), python=platform.python_version(),
        distro=Path("/etc/os-release").read_text(), cpuinfo=Path("/proc/cpuinfo").read_text(),
        memory=Path("/proc/meminfo").read_text(), host=host,
        affinity=sorted(os.sched_getaffinity(0)), stack=resource.getrlimit(resource.RLIMIT_STACK),
        clock=time.get_clock_info("monotonic").__dict__,
        start_utc_ns=time.time_ns(), load_before=os.getloadavg(),
        wasmoon="0.18.0; x64 JIT with cancellation-capable codegen, 16 MiB fiber",
        wasmtime="50.0.0 C API; Cranelift, no cache; fuel/epoch/parallel compilation off; 512 KiB Wasm stack",
    ))


def populate(run, cases, builder, cli, build_processes, variants=VARIANTS):
    artifacts = {}
    builds = []
    volumes = []
    for case in cases:
        name = case["id"]
        path = run.out / name
        path.mkdir()
        original = path / "original.wasm"
        if case["kind"] == "build":
            build_scale(original, case["functions"], case["instructions"], case["bytes"])
        else:
            shutil.copyfile(ROOT / case["path"], original)
        if sha256(original) != case["sha256"]:
            raise ValueError(f"wrong copy: {name}")
        run.command(f"{name}-validate-original", ["wasm-tools", "validate", original])
        original_start = check_start(original, case)
        expected = path / "expected.stdout"
        expected.write_bytes(case["stdout"].encode("utf-8"))
        outputs = {"original": original}
        for variant in variants[1:]:
            for rep in range(build_processes):
                product = path / f"{variant}-{rep}.wasm"
                label = f"{name}-{variant}-build-{rep}"
                stdout, row = run.command(
                    label, native_build_argv(builder, variant, case, path, rep))
                phases = {phase: int(ns) for phase, ns in map(str.split, stdout.splitlines())}
                if tuple(phases) != (FUEL_STAGES if variant == "fuel" else BUILD_STAGES):
                    raise ValueError(f"incomplete construction phases: {label}")
                digest = sha256(product)
                if rep == 0:
                    outputs[variant] = product
                else:
                    if digest != sha256(outputs[variant]):
                        raise ValueError(f"non-deterministic build: {label}")
                    product.unlink()
                builds.append(dict(case=name, variant=variant, process=rep,
                                   phases_ns=phases, artifact_sha256=digest, **row))
            run.command(f"{name}-validate-{variant}", ["wasm-tools", "validate", outputs[variant]])
            check_start(outputs[variant], case, variant=variant, original_start=original_start)
        reports = {}
        for variant in (name for name in variants if name in CODEGEN):
            cli_product = path / f"cli-{variant}.wasm"
            report = path / manifest_name(variant)
            args = cli_build_argv(cli, variant, case, path)
            _, row = run.command(f"{name}-cli-{variant}", args)
            digest = sha256(outputs[variant])
            if sha256(cli_product) != digest:
                raise ValueError(f"native and wasm production path disagree: {name}/{variant}")
            cli_product.unlink()
            builds.append(dict(case=name, variant=f"{variant}-cli", artifact_sha256=digest, **row))
            if case["kind"] != "build":
                run.command(f"{name}-verify-{report.stem}",
                            ["moonrun", cli, "verify", outputs[variant], "--report", report])
                details = json.loads(report.read_bytes())
                if (details["passes"] != ["FuelPass", "GrowthPass", "StackPass"]
                        or details["instrumentation"]["codegen"] != CODEGEN[variant]):
                    raise ValueError(f"wrong production metadata: {name}/{variant}")
                reports[variant] = report.stat().st_size
        for variant, artifact in outputs.items():
            size = artifact.stat().st_size
            limit = original.stat().st_size
            status = "PASS" if (size <= limit * 2 if limit >= 10240 else size - limit <= 10240) else "FAIL"
            volumes.append(dict(case=name, kind=case["kind"], variant=variant, bytes=size,
                                sha256=sha256(artifact), original_bytes=limit,
                                a19=status if case["kind"] != "build" and variant in CODEGEN else None,
                                sidecar_bytes=reports.get(variant)))
        artifacts[name] = (expected, [outputs[key] for key in variants])
        write_json(run.out / "builds.json", builds)
        write_json(run.out / "volumes.json", volumes)
    return artifacts


def manifest_name(variant):
    return "manifest.json" if variant == "p0" else f"manifest-{variant}.json"


def native_build_argv(builder, variant, case, path, rep):
    return [builder, variant, path / "original.wasm", path / f"{variant}-{rep}.wasm",
            case["stack_units"], case["depth"], int(bool(case["stdout"]))]


def cli_build_argv(cli, variant, case, path, *, explicit_layout=True):
    args = ["moonrun", cli, path / "original.wasm", "-o", path / f"cli-{variant}.wasm",
            "--profile", "production-v1", "--fuel", FUEL, "--max-stack-units",
            case["stack_units"], "--max-call-depth", case["depth"],
            "--max-memory-pages", "64", "--max-table-elements", "64"]
    if explicit_layout:
        args += ["--codegen", variant]
    if case["stdout"]:
        args += ["--allow-import", FD_WRITE]
    if case["kind"] != "build":
        args += ["--report", path / manifest_name(variant)]
    return args


def measure(run, cases, workers, artifacts, protocol, smoke, first_group, variants=VARIANTS, cells=None):
    warmup = 1 if smoke else protocol["warmups"]
    count = 2 if smoke else protocol["samples"]
    size = 1 if smoke else protocol["processes"]
    nvariants = len(variants)
    jobs = [(engine, case, window, batch, group)
            for engine in ENGINES for case in cases for window, batch in case["windows"].items()
            for group in range(first_group, first_group + size)
            if cells is None or (engine, case["id"], window) in cells]
    random.Random(f"{protocol['schedule_seed']}/{first_group}").shuffle(jobs)
    with (run.out / "samples.jsonl").open("w", encoding="utf-8") as output:
        for engine, case, window, batch, group in jobs:
            name = case["id"]
            label = f"{name}-{engine}-{window}-{group}"
            generator = random.Random(f"{protocol['schedule_seed']}/{label}")
            cycles = [generator.sample(range(nvariants), nvariants) for _ in range(warmup + count)]
            order = bytes(i for cycle in cycles for i in cycle)
            schedule = run.out / (label + ".schedule")
            schedule.write_bytes(order)
            expected, modules = artifacts[name]
            value = case["result_i32"]
            stdout, process = run.command(label, [
                workers[engine], schedule, window, batch, int(bool(case["stdout"])),
                case["entry"] or "-", value if value is not None else "-", expected, *modules])
            lines = stdout.splitlines()
            if len(lines) != len(order) + nvariants or (run.out / process["stderr"]).stat().st_size:
                raise ValueError(f"invalid engine transcript: {label}")
            for variant, line in zip(variants, lines[:nvariants], strict=True):
                match = re.fullmatch(r"compile (\d+) (\d+) (\d+)", line)
                if not match:
                    raise ValueError(f"invalid compile row: {label}: {line}")
                load, jit, verify = map(int, match.groups())
                row = dict(kind="compile", case=name, engine=engine, window=window, group=group,
                           variant=variant, pid=process["pid"], parse_or_read_ns=load,
                           jit_ns=jit, verify_ns=verify, process_peak_rss_kib=process["peak_rss_kib"])
                output.write(json.dumps(row) + "\n")
            for index, (variant_index, line) in enumerate(zip(order, lines[nvariants:], strict=True)):
                match = re.fullmatch(r"sample (\d) (\d+) (\d+)", line)
                if not match:
                    raise ValueError(f"invalid sample row: {label}: {line}")
                actual, instantiate, execute = map(int, match.groups())
                total = instantiate + execute
                if variant_index != actual or total <= 0 or (window == "hot" and instantiate):
                    raise ValueError(f"sample order or time mismatch: {label}")
                cycle, position = divmod(index, nvariants)
                row = dict(kind="sample", case=name, engine=engine, window=window, group=group,
                           variant=variants[actual], pid=process["pid"], cycle=cycle,
                           position=position, batch=batch, warmup=cycle < warmup,
                           instantiate_start_ns=instantiate, entry_ns=execute, total_ns=total)
                output.write(json.dumps(row) + "\n")
            output.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--wasmtime-c-api", required=True, type=Path)
    parser.add_argument("--host-record", required=True, type=Path)
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument("--compare-p1", action="store_true", help="interleave original, P0 and P1")
    comparison.add_argument("--compare-layouts", action="store_true",
                            help="interleave original, fuel-only P0 and all full layouts")
    comparison.add_argument("--compare-prefix", action="store_true",
                            help="pilot the exact prefix candidate against P2 and the original")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--build-only", action="store_true", help="refresh all construction evidence")
    parser.add_argument("--append-to", type=Path, help="add three independent processes per cell to a prior run")
    parser.add_argument("--cell", action="append", nargs=3, metavar=("ENGINE", "CASE", "WINDOW"),
                        help="with --append-to, sample only the specified borderline cells")
    opts = parser.parse_args()
    if opts.compare_prefix and (opts.smoke or opts.append_to):
        parser.error("--compare-prefix uses its own pilot protocol")
    if opts.cell and not opts.append_to:
        parser.error("--cell requires --append-to")
    if opts.build_only and opts.append_to:
        parser.error("--build-only and --append-to are mutually exclusive")
    if opts.append_to:
        opts.append_to = opts.append_to.resolve()
        if opts.append_to.parent != opts.out.resolve().parent:
            parser.error("initial and supplemental run directories must share a parent")
    lib = opts.wasmtime_c_api.resolve() / "lib/libwasmtime.so"
    if sha256(lib) != "3127ca42fe7cdd3f0a43a358e79177dcfedd46c1746329826403b9d854de6178":
        raise ValueError("requires the frozen Wasmtime 50.0.0 Linux x86_64 C API library")
    run = Run(opts.out.resolve())
    data = read_dataset()
    protocol = data["sampling"]
    variants = (PREFIX_VARIANTS if opts.compare_prefix else S20_VARIANTS if opts.compare_layouts
                else P1_VARIANTS if opts.compare_p1 else VARIANTS)
    if opts.compare_prefix:
        protocol = {**protocol, "samples": PREFIX_PILOT_SAMPLES}
    cases = [case for case in data["entries"] if case["split"] == "tuning"]
    cells = {tuple(cell) for cell in opts.cell} if opts.cell else None
    available = {(engine, case["id"], window) for engine in ENGINES
                 for case in cases for window in case["windows"]}
    if cells is not None and not cells.issubset(available):
        parser.error("--cell must select an engine and an applicable tuning window")
    workspace = BENCH / "native"
    native = workspace / "_build/native/release/build/Atman-Angle/fuelguard-bench"
    for package in ("build", "wasmoon"):
        run.command(f"build-worker-{package}", ["moon", "build", "--target", "native",
                    "--release", package], cwd=workspace)
    workers = {}
    for package in ("build", "wasmoon"):
        binary = native / package / f"{package}.exe"
        workers[package] = shutil.copy2(binary, run.out / package)
    c_api = opts.wasmtime_c_api.resolve()
    workers["wasmtime"] = run.out / "wasmtime-worker"
    run.command("build-worker-wasmtime", [
        "gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", c_api / "include",
        BENCH / "wasmtime.c", "-L", c_api / "lib", "-Wl,-rpath,$ORIGIN",
        "-lwasmtime", "-o", workers["wasmtime"]])
    run.command("build-instrument-cli", ["moon", "build", "--target", "wasm", "--release",
                                       "cmd/instrument"])
    cli = ROOT / "_build/wasm/release/build/cmd/instrument/instrument.wasm"
    workers["cli"] = shutil.copy2(cli, run.out / "instrument.wasm")
    shutil.copy2(lib, run.out / lib.name)
    lock_run(run, data, workers, lib, opts.host_record, opts.smoke, opts.append_to, opts.build_only, variants, cells)
    if opts.compare_prefix:
        write_json(run.out / "pilot-protocol.json", protocol)
    if opts.append_to:
        previous = json.loads((opts.append_to / "environment.json").read_bytes())
        current = json.loads((run.out / "environment.json").read_bytes())
        fields = ("binaries", "dataset_sha256", "tools", "wasmtime_lib_sha256",
                  "host", "affinity", "stack", "uname")
        if (previous.get("append_of") or previous.get("build_only")
                or tuple(previous.get("variants", VARIANTS)) != variants
                or previous["smoke"] or opts.smoke or any(previous[key] != current[key] for key in fields)):
            raise ValueError("appended run differs from the frozen environment")
        from summarize import validate_construction

        validate_construction(opts.append_to, data, variants=variants)
        artifacts = {}
        for case in cases:
            if case["windows"]:
                directory = opts.append_to / case["id"]
                expected = directory / "expected.stdout"
                if expected.read_bytes() != case["stdout"].encode("utf-8"):
                    raise ValueError(f"changed stdout oracle: {case['id']}")
                artifacts[case["id"]] = (expected, [directory / name for name in
                    ("original.wasm" if variant == "original" else f"{variant}-0.wasm"
                     for variant in variants)])
        first_group = protocol["processes"]
    else:
        artifacts = populate(run, cases, workers["build"], workers["cli"],
                             1 if opts.smoke else protocol["build_processes"], variants)
        first_group = 0
    if not opts.build_only:
        measure(run, cases, workers, artifacts, protocol, opts.smoke, first_group, variants, cells)
    write_json(run.out / "finished.json", dict(
        finish_utc_ns=time.time_ns(), load_after=os.getloadavg(),
        samples_sha256=None if opts.build_only else sha256(run.out / "samples.jsonl"),
    ))


if __name__ == "__main__":
    main()
