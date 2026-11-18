# FuelGuard tuning benchmarks

The frozen [dataset](dataset.json) contains the S01 application inputs F0–F3,
two tuning microbenchmarks, three construction scales, and five independent
holdout binaries for S21. The holdout applications vary the inputs or job sizes
of the same workload families. The runner checks their size and SHA-256 when
it reads the manifest. It only constructs and runs entries marked `tuning`.
The application workloads determine the geometric means. The arithmetic
microbenchmarks exercise core start without an export and a repeatable scalar
export. Their timing results are reported separately.

## Run on Linux x86_64

Use MoonBit `0.1.20261104 (940aa18)`, Python 3.12 with NumPy 1.26.4, GCC 13.3,
wasm-tools 1.263.0 and the Wasmtime 50.0.0 CLI and C API distribution.
The wasmoon worker compiles against the Mooncakes 0.18.0 libraries. Use the
[Wasmtime v50 release](https://github.com/bytecodealliance/wasmtime/releases/tag/v50.0.0)
archive `wasmtime-v50.0.0-x86_64-linux-c-api.tar.xz`, SHA-256
`631643d8be5dac2a1abe026528f0ca18a515bce275bcfa7eb9731c9468a592f1`.
The runner checks the shared library hash. It copies the actual workers and
library into the run directory. The Windows host record is a JSON object
with an `ac` Boolean and current `scheme` string from `powercfg /getactivescheme`,
plus the OS build and CPU topology. The reference setup is in the
[S18 evidence](../docs/evidence/S18.md).

```bash
LC_ALL=C python3 -B bench/run.py --out _build/s18-baseline \
  --host-record _build/s18-host.json \
  --wasmtime-c-api /path/to/wasmtime-v50.0.0-x86_64-linux-c-api
python3 -B bench/summarize.py _build/s18-baseline --out _build/s18-report.json
```

Add `--smoke` to a separate run for a short, non-gating trial. If a formal
interval straddles a threshold, use a new sibling output directory with
`--append-to _build/s18-baseline` and summarize the initial and appended
directories in order. This adds three groups to every cell. For an individual borderline interval,
add `--cell ENGINE CASE WINDOW` for each affected cell. Both forms retain
all prior samples. A remaining interval that straddles a threshold fails
the candidate gate.

Use `--build-only` to collect new construction evidence without running
workloads. Pass its directory as `--detailed-build` to the summarizer. This
requires an identical frozen environment and byte-identical variants and
sidecars. The original runtime evidence stays in the baseline directory.

`dataset.py` documents how the supplied bytes were produced. It requires a
fresh output directory and refuses to overwrite the frozen manifest. Keep
the original manifest and bytes for downstream slices. The maximum build
input has 4 MiB, 4,096 functions and 1,048,576 body instructions. It uses
straight-line const/drop pairs and a padding custom section, so the three
scales change all three size dimensions. This measures the named recipe,
including validation and encoding of the padding.

## S19 P0/P1 comparison

Pass `--compare-p1` to interleave original, P0 and P1 in the same independent
processes using the existing frozen schedules, windows and budgets. The
command generates full protection for both candidates and verifies that the
CLI and phased builder produce the same artifact for each candidate. The
report includes paired P1/P0 ratios and the P1 gates against the original.
The S18 original/Fuel-only/P0 invocation remains available.

```bash
LC_ALL=C python3 -B bench/run.py --compare-p1 --out _build/s19-benchmark   --host-record _build/host.json   --wasmtime-c-api /path/to/wasmtime-v50.0.0-x86_64-linux-c-api
python3 -B bench/summarize.py _build/s19-benchmark --out _build/s19-report.json
```

## S20 layout comparison

Use `--compare-layouts` to interleave the original, Fuel-only P0 and full P0,
P1 and P2 in every process. All construction and timing use the frozen tuning
split. The report gives each full layout its own A17, A19 and A20 result.
`performance_eligible` lists layouts that pass all three of those gates.
Default selection also requires A16/A18 correctness evidence. See
[S20](../docs/evidence/S20.md) for the frozen rule and selection record.

```bash
LC_ALL=C python3 -B bench/run.py --compare-layouts --out _build/s20-benchmark \
  --host-record _build/host.json --wasmtime-c-api /path/to/wasmtime-v50.0.0-x86_64-linux-c-api
python3 -B bench/summarize.py _build/s20-benchmark --out _build/s20-report.json
```

`--compare-prefix` runs a tuning pilot interleaving the original, P2 and
`p2-prefix` with 30 timed samples per process. It retains the three processes,
five warm-ups, frozen cases, budgets and windows. The replay report marks the
pilot and does not use it for default selection.

## Windows and statistics

The wasmoon worker reuses a verified native artifact. Wasmtime reuses
a compiled module. A lifecycle observation starts before creating the
instance/store, includes core start execution, and ends at business entry
completion. The workers record instance plus start and entry separately.
The fresh instance closes after each observation. A hot worker initializes
separate instances before timing and retains each instance across its samples.
The timers use Linux `CLOCK_MONOTONIC`. Each short-workload sample is a
fixed-size batch, with reports in ns per lifecycle or call. Exact stdout bytes,
scalar return values, and success/trap status are checked on every sample.
The pure start microbenchmark also asserts its checksum in guest code.
WASI output is captured in process. The Wasmtime C API compile phase includes
its decoding and validation, and wasmoon reports read/parse/validate,
native compilation, and native artifact verification separately.

Each independent process loads every variant in the selected comparison and runs one
seed-permuted order per cycle. Each variant receives 5 warm-ups followed by
300 timed samples in each of 3 processes. Workload, engine, window, and
process job order is also seeded. CPU pinning is inherited by every child
and the workers execute serially. All measured observations are retained.
`summarize.py` uses paired bootstrap resampling across variants, drawing
process groups with replacement and then whole interleaved cycles within
each sampled group. It computes pooled sample medians and p95s using
linear interpolation, ratios of matching quantiles, and percentile 95%
intervals from 10,000 seeded replicates. The geometric mean is computed
across the four application median ratios within a single engine and
window. Candidate gates compare upper interval bounds to the frozen
2x and 3x limits.

Full P0 uses the built-in `inline-per-instruction-v1` path. The phased
native builder and ordinary Wasm CLI must produce the same bytes. The
Fuel-only ablation uses the same static and dynamic charges, including grow
surcharges, and lets the original engine enforce the original Wasm limits
and return the native grow result. Its artifact carries no production marker.
CLI process wall time and RSS include output publication. Application and
microbenchmark CLI runs also write and verify the manifest sidecar.
CLI runs of the construction scales time the Wasm publication path.
P0 construction gate results use the existing 10 s and 512 MiB limits.

## Evidence layout

- `dataset.json`, `environment.json`, `finished.json` identify the inputs,
  environment, exact source and binary SHA-256s, and raw sample digest.
- `commands.jsonl` records exact argv, working directory, exit status, PID,
  wall ns, Linux peak RSS in KiB, faults, context switches, and log names.
- `samples.jsonl` has `compile` and `sample` rows keyed by workload, engine,
  window, process group and variant. Sample rows include warm-up status,
  schedule position, cycle, batch count, phase ns, and total ns.
- `builds.json` holds one row per construction process with stage durations
  and output SHA-256. `volumes.json` has Wasm and sidecar sizes.
- Per-workload directories retain the exact original, Fuel-only and P0 Wasm,
  expected stdout, and the representative P0 manifest. Each worker's
  binary schedule and raw stdout/stderr are saved beside the JSON data.

S18 evaluates the measured P0 candidate. The S21 final A17–A20 status
remains `NOT_RUN`.
