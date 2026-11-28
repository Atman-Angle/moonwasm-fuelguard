# Installation and Migration

FuelGuard `0.2.2` is published as a Mooncakes module. The Wasm CLI can be
invoked without compiling the repository:

```bash
moonx Atman-Angle/moonwasm-fuelguard/cmd/instrument@0.2.2 --version
```

For a source checkout or a local source package, use MoonBit 1.0 RC, Python 3,
Git, and a POSIX shell. Prepare dependencies, then build the Wasm CLI:

```bash
moon update
python3 -B scripts/prepare-dependencies.py .
moon check --frozen --target wasm --deny-warn
moon build --frozen --target wasm --release cmd/instrument
```

The built CLI is `_build/wasm/release/build/cmd/instrument/instrument.wasm`.
Run it with `moonrun`, or install the `scripts/fuelguard-instrument` launcher
beside it on Linux.

## Rebuilding an artifact

Always start from the original, uninstrumented Wasm module. Remove old model or
layout options when moving to the current production profile. Configure an
explicit memory or table limit for each corresponding resource in the input.

```bash
moon run cmd/instrument --target wasm -- \
  original.wasm -o protected.wasm \
  --fuel 100000 \
  --max-stack-units 100000 \
  --max-call-depth 128 \
  --max-memory-pages 64 \
  --max-table-elements 64 \
  --report protected.json
```

Use `instrument verify protected.wasm --report protected.json` to check that a
Wasm file and its manifest belong together. The manifest records the tool,
model, configuration, and input/output hashes. See [manifest v2](manifest-v2.md).

## Compatibility profiles

The default profile is `production-v1` with Fuel v2, Growth v1, Stack v2, and
the `fuel-v2-inline-v1` code layout. The explicitly named `fuel-growth-v1` and
`legacy` profiles remain available for instrumenting original modules with
the earlier metering behavior.
Use the original module to create a new artifact when changing profiles.

## Linux runner

The native runner is supported on x86_64 Linux. Prepare its dependencies and
run its checks from `cmd/run`:

```bash
python3 -B scripts/prepare-dependencies.py cmd/run
cd cmd/run
moon check --frozen --target native --deny-warn
moon test --frozen --target native
```

Windows native runner tests are not supported. The Wasm instrumentation CLI
remains usable through MoonBit's Wasm target on Windows.
