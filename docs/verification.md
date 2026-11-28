# Verify FuelGuard on Linux

Run from an x86_64 Linux checkout on a Linux filesystem. Use MoonBit 1.0 RC,
Python 3.10+, Bash, and a C toolchain. Install [Wasmtime 50.0.0](https://github.com/bytecodealliance/wasmtime/releases/tag/v50.0.0)
and [wasm-tools 1.263.0](https://github.com/bytecodealliance/wasm-tools/releases/tag/v1.263.0)
on PATH. Prepare the source dependencies and install the wasmoon CLI.

```bash
moon update
python3 -B scripts/prepare-dependencies.py . cmd/run integration/generated/worker
moon install Milky2018/wasmoon/cmd/wasmoon@0.18.0
export PATH="${MOON_HOME:-$HOME/.moon}/bin:$PATH"
```

Run the end-to-end instrumentation check, then exercise the module in both
engines.

```bash
bash scripts/check-e2e.sh
bash scripts/check-runtime-linux.sh
```

Run the correctness suite, the generated differential corpus, and refusal
checks from the root. The runner writes a report and reproduction data under
`_build/` or the fresh directory given to `--out`.

```bash
python3 -B integration/acceptance/check.py --group correctness --group generated --group rejections
```

The generated corpus independently validates the original and instrumented
Wasm and compares observations in wasmoon and Wasmtime. Replay a particular
generated case using its seed and index.

```bash
python3 -B integration/generated/check.py replay --seed 270019 --index 19
```
