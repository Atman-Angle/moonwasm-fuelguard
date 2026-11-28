# Measure FuelGuard overhead

Use x86_64 Linux, MoonBit 1.0 RC, Python with NumPy, GCC, and the
[runtime tools](verification.md). Extract the Linux x86_64 C API archive from
[Wasmtime 50.0.0](https://github.com/bytecodealliance/wasmtime/releases/tag/v50.0.0).
Pass its directory and a host record to the runner. The host record is JSON
with `ac` and `scheme` fields. Record the actual power state and policy.

```bash
python3 -B scripts/prepare-dependencies.py . bench/native
python3 -B bench/run.py --compare-fuel-v2 --smoke --out _build/perf-smoke \
  --host-record /path/to/host.json \
  --wasmtime-c-api /path/to/wasmtime-v50.0.0-x86_64-linux-c-api
python3 -B bench/summarize.py _build/perf-smoke --out _build/perf-smoke.json
```

A full comparison uses the same commands without `--smoke`. Freeze a complete
tuning run with the summarizer's `--freeze-candidate` option, then pass that
run and lock to `bench/run.py --compare-fuel-v2 --holdout` using
`--candidate-run` and `--candidate-lock`. Use a fresh output directory for
each run. The report shows original, Fuel-only, and fully protected results
with separate lifecycle and applicable hot-call measurements.

For the representative applications, the runtime targets for full protection
are a geometric-mean ratio of at most 2× per engine and window, judged by the
upper bound of the 95% confidence interval, and a median and p95 ratio of at
most 3× per application. An original module of at least 10 KiB has a Wasm size
target of at most 3× its original size. Smaller modules have a growth target
of at most 15 KiB. The report lists the manifest size separately.
