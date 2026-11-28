# MoonWasm FuelGuard

[![MoonBit](https://img.shields.io/badge/MoonBit-1.0.0--rc1-111827?style=flat-square)](https://www.moonbitlang.com/blog/moonbit-1-0-rc)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-16a34a?style=flat-square)](LICENSE)

Build-time fuel metering and resource guards for MoonBit WebAssembly modules.

FuelGuard instruments a normal `moon build --target wasm` module with a fixed
execution budget. It can also cap WebAssembly memory growth, externref table
growth, abstract stack units, and logical call depth. Exhaustion records a trap
code and source site. Instrumentation adds no imports and requires no host-side
fuel API.

FuelGuard is a resource-control tool, not a security sandbox. It does not limit
host imports, wall-clock time, or file and network access.

## Installation

FuelGuard is published on [Mooncakes](https://mooncakes.io/docs/Atman-Angle/moonwasm-fuelguard).
The latest published version is `0.2.2`.

The Wasm CLI can be run directly with `moonx`:

```bash
moonx Atman-Angle/moonwasm-fuelguard/cmd/instrument@0.2.2 --version
```

For a source checkout, use MoonBit 1.0 RC, Python 3, Git, and a POSIX shell.
Prepare the pinned dependencies before checking or testing the project:

```bash
moon update
python3 -B scripts/prepare-dependencies.py .
moon check --frozen --target wasm --deny-warn
moon test --frozen --target wasm
```

The Linux native runner in `cmd/run` additionally requires an x86_64 Linux
environment and the wasmoon dependency. Windows native runner tests are not
supported. See the [installation and migration guide](docs/migration.md).

## Instrument a module

The repository includes a small real MoonBit fixture at `fixtures/hello/hello.wasm`.
The production profile requires stack and depth limits, and requires explicit
limits for every memory or table present in the input module.
Use fresh output paths. On WSL, write to the Linux filesystem if the mounted
drive lacks the no-replace rename required for publication.

```bash
mkdir -p _build
moon run cmd/instrument --target wasm -- \
  fixtures/hello/hello.wasm \
  -o _build/hello.fuel.wasm \
  --fuel 100000 \
  --max-stack-units 100000 \
  --max-call-depth 128 \
  --max-memory-pages 64 \
  --max-table-elements 64 \
  --allow-import wasi_snapshot_preview1.fd_write \
  --report _build/hello.fuel.json
```

The pipeline validates each pass and the final module before encoding.
The optional report records the input and output SHA-256,
model versions, configuration, and deterministic output declaration.

Verify a delivered Wasm and report pair before running it:

```bash
moon run cmd/instrument --target wasm -- \
  verify _build/hello.fuel.wasm --report _build/hello.fuel.json
```

See [manifest v2](docs/manifest-v2.md) for the report fields and verification
rules.

Imports are matched by exact module and field name. Use
`--allow-import-pair MODULE FIELD` when either name contains a dot. Use
`--stack-layout` to inspect per-function stack costs.

## Run an instrumented module

`cmd/instrument` is the Wasm/moonx-compatible instrumentation entry point.
`cmd/run` is the Linux native adapter for wasmoon and trap diagnostics.

```bash
python3 -B scripts/prepare-dependencies.py cmd/run
ulimit -s 8192
cd cmd/run
moon run --frozen --target native --release . -- \
  ../../_build/hello.fuel.wasm \
  --wasi --allow-import wasi_snapshot_preview1.fd_write --wasi-stdout
```

For a named export, use `--invoke NAME` and one `--arg VALUE` per numeric
argument. The default export is `_start`. The runner discards a trapped
instance before returning the diagnostic.

## How it works

The built-in production pipeline is:

```text
decode and input policy -> analysis -> Fuel -> Growth -> Stack -> validation -> encode
```

Fuel uses versioned weighted spans and checked i64 dynamic costs. Growth guards
check initial and requested memory/table capacity. Stack checks reserve a
versioned per-call cost before original calls and enforce a logical depth limit.
See [Fuel v2](docs/fuel-v2.md) for the public metering model.

The diagnostic exports are `__moonwasm_trap_code` and
`__moonwasm_trap_site`. Codes `1` through `5` identify fuel, memory growth,
table growth, stack-unit, and logical-depth failures.

## Supported input scope

FuelGuard accepts the documented production Wasm subset and rejects unsupported
features explicitly. The current scope includes scalar numeric instructions,
structured control flow, one memory, one fixed internal funcref table, selected
reference operations, function imports with an exact allowlist, and the
production Fuel, Growth, and Stack passes.

SIMD, GC, component-model modules, multiple memories or tables, shared memory,
threads, tail calls, exception handling, stack switching, mutable call tables,
and escaping function references are outside the supported scope. See the
[support matrix](docs/support-matrix.md) before instrumenting an unfamiliar
module.

## Examples and checks

Build the included demo and run the end-to-end check:

```bash
bash scripts/check-e2e.sh
moon test --target wasm
```

The end-to-end check builds a real MoonBit Wasm fixture, instruments it twice,
checks that the output is non-empty and contains the diagnostic export, and
checks byte-for-byte determinism between the two runs.
See [verification](docs/verification.md) and [benchmarks](docs/benchmarks.md)
for Linux reproduction commands.

## Repository layout

```text
cmd/instrument/        Wasm/moonx-compatible instrumentation CLI
cmd/run/               Linux native runner adapter
runner/                Portable trap classification and run options
fixtures/              Real MoonBit Wasm examples and workloads
integration/            Reproducible correctness and runtime checks
scripts/                Dependency preparation and delivery helpers
docs/                  Public installation, format, scope, and license docs
```

## License

Apache-2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE), and
[THIRD_PARTY.md](THIRD_PARTY.md) for project and dependency notices.

FuelGuard uses the published [FuelGuard codec](https://github.com/Atman-Angle/fuelguard-wasm-codec)
for WebAssembly decoding, validation, encoding, and structured AST support.
