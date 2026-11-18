# MoonWasm FuelGuard

[![Status: prototype](https://img.shields.io/badge/status-prototype-f59e0b?style=flat-square)](#current-status)
[![Scope: Fuel, Growth, Stack](https://img.shields.io/badge/scope-Fuel%2C%20Growth%2C%20Stack-2563eb?style=flat-square)](#current-status)
[![Target: wasm](https://img.shields.io/badge/target-wasm-7c3aed?style=flat-square)](#current-status)
[![MoonBit](https://img.shields.io/badge/MoonBit-0.1.20261016-111827?style=flat-square)](https://www.moonbitlang.com/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-16a34a?style=flat-square)](LICENSE)

Build-time fuel metering and resource guards for MoonBit WebAssembly modules.

MoonWasm FuelGuard instruments a normal `moon build --target wasm` module with a
fixed execution budget. The CLI can also cap WebAssembly memory growth and
externref table growth. Exhaustion records a trap code and site. Instrumentation
adds no imports and requires no host-side fuel API.

> FuelGuard is a resource-control tool, not a security sandbox. It does not limit
> host imports, wall-clock time, or file and network access.

## Production upgrade target (v3)

The 2026-11-10 review requested finer metering, stack protection, and independent
runtime tests. The current production-v1 pipeline combines i64 fuel accounting,
growth guards and pre-call stack and depth limits. Production readiness and
performance are pending their release gates.

The v3 target adds versioned weighted metered blocks, checked i64 dynamic costs,
pre-call abstract stack and depth limits, growth guards, failure-only site
reporting, and reproducible manifests. Wasmoon remains the Linux product runner;
Wasmtime becomes a required independent test runtime. Production features are
explicitly allowlisted; mutable/escaping funcref tables are excluded initially.
S01 froze the allowlist against four real MoonBit artifacts. As of S25
(2026-11-18), every SIMD instruction and `v128` value type is explicitly
refused per the application scope, and the benchmark workloads were rebuilt
with self-contained scalar implementations that contain no SIMD. See the
[support matrix](docs/implementation/support-matrix.md)
and [environment lock](docs/implementation/environment-lock.md).

FuelGuard will implement its own MoonBit analysis, metering, stack/growth rewrites
and P0/P1/P2 code generators. Upstream instrumentation projects are references,
not production backends. Starshine remains the codec/validator dependency.
See the [project performance design](docs/12_FuelGuard高性能实现方案.md).

The S20 tuning comparison measured inline, shared-helper and hybrid layouts
with the same semantics. All three exceeded the performance gates in the
[acceptance plan](docs/09_验证与验收计划.md). See the [S20 results](docs/evidence/S20.md).
The CLI defaults to production-v1, which requires
both `--max-stack-units` and `--max-call-depth`. Use `--stack-layout` to inspect
the audited per-function costs.

## Why FuelGuard

MoonBit's primary runtime artifact is WebAssembly, but the MoonBit toolchain and
the current MoonBit hosts do not provide a portable instruction budget:

- `moon test` has no fuel or timeout option, so a runaway wasm test can stall CI.
- `moon_cove` reports source coverage; it does not impose an execution budget.
- wasm5 has no fuel support, and wasmoon's `fuel`/`budget` options are not implemented.
- Rust/C++ instrumentation tools cannot be embedded cleanly in a MoonBit build.

FuelGuard moves the budget into the module at build time. A host only needs to load
and run the instrumented wasm; it does not need to implement fuel accounting.
The goal is a portable, reproducible runtime contract, not a gas model identical
to Wasmtime.

## Current status

| Area | Status |
| --- | --- |
| Input policy | Rejects GC types, multiple memories/tables, and reserved exports |
| Decode / validate / encode | Implemented with staged errors |
| Pass API and pipeline | Fixed validation pipeline; third-party passes can be inserted |
| FuelPass | The CLI uses P0 inline debit checks when no layout is specified. Production-v1 also accepts `--codegen p1` for shared checks and `--codegen p2` for the static hybrid candidate. |
| `instrument` CLI | Wasm file pipeline for Fuel, Growth, and Stack. Use a new output path for each run. |
| Real MoonBit fixture | Built, instrumented, and checked end to end |
| Growth guards | CLI caps defined wasm32 memory and externref table growth. The respective grow instructions require explicit limits. |
| Stack protection | Call-site stack and depth budgets with export, start, and fixed-table wrappers. [S11 evidence](docs/evidence/S11.md) · [S12 evidence](docs/evidence/S12.md) |
| Native `run` adapter | Linux x86_64 with wasmoon 0.18.0, trap diagnostics, and instance retirement. [S13 evidence](docs/evidence/S13.md) |
| Runtime smoke checks | Linux S02 verified export and initialization traps on wasmoon and Wasmtime |
| Named differential corpus and demo | S16 checks original and protected Wasm on wasmoon and Wasmtime. [S16 evidence](docs/evidence/S16.md) |
| Generated corpus and unified acceptance | S17 validates 10,000 distinct inputs and reports all 24 gates. [S17 evidence](docs/evidence/S17.md) |
| Performance and release gates | Pending |
| mooncakes release | Not published |

## Quick start

Quick start requires MoonBit, Git, and a POSIX shell. S12/S13 tested MoonBit
`0.1.20261016` on Windows for the Wasm packages and `0.1.20261104` on Linux
for the native runner.

```bash
git clone https://github.com/Atman-Angle/moonwasm-fuelguard.git
cd moonwasm-fuelguard

moon check --target wasm --deny-warn
moon test --target wasm
```

Instrument the included real MoonBit fixture:

```bash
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

The CLI stages and verifies files in private subdirectories of their destinations, then
publishes the Wasm and finally the optional manifest with no replacement.
`--report` writes a static JSON manifest with the input and output SHA-256,
versioned configuration, actual pass order, appended indexes, and original
instruction coordinates. [Manifest format](docs/implementation/manifest-v1.md)

To check a delivered pair before use:

```bash
moon run cmd/instrument --target wasm -- verify _build/hello.fuel.wasm --report _build/hello.fuel.json
```

Publication requires a filesystem that supports no-replace rename. In WSL,
use the Linux filesystem for destinations when a mounted Windows drive rejects
this operation. The Windows Moonrun host can publish to the tested NTFS drive.

Run the quality checks:

```bash
bash fixtures/hello/build.sh
bash scripts/check-e2e.sh
bash scripts/check-cli-failures.sh
```

In `production-v1`, specify `--max-memory-pages` and `--max-table-elements` for
every corresponding resource present in the input. A module whose initial size exceeds a configured
limit is rejected before output. The original Wasm maximum remains in force, so
a grow within the configured limit can still return `-1` and consume fuel.

Production-v1 matches imports by exact module and field. Use one dot to
separate two nonempty names in `--allow-import module.field`. Names containing
a dot cannot be added via this CLI. Use `--profile fuel-growth-v1` to migrate
commands that used Fuel and Growth with the production input checks before S12.
This mode can report a stack layout and emits its own profile marker. Use
`--profile legacy` for the earlier explicitly marked compatibility path.
Instructions without a `fuel-v1` price in a function body are rejected in this mode.
Both compatibility paths run without runtime stack or depth limits.

Use `--profile fuel-growth-v1 --stack-layout` to inspect per-function `C` before
choosing production-v1 stack and depth limits. A trapped instance must be
discarded. [S11 stack evidence](docs/evidence/S11.md) · [S12 pipeline evidence](docs/evidence/S12.md)

## How it works

Current production-v1 pipeline:

```mermaid
flowchart LR
    input["Input .wasm"] --> decode["Decode + input policy"]
    decode --> plan["Analyze + plan append ranges"]
    plan --> fuel["FuelPass + validate"]
    fuel --> growth["GrowthPass + validate"]
    growth --> stack["StackPass + validate"]
    stack --> validate["Audit invariants + validate"]
    validate --> encode["Encode"]
    encode --> output["Output .wasm"]
```

Core invariants:

- Instrumentation never adds imports.
- Fuel is fixed at instrumentation time; there is no runtime setter.
- Every pass output is validated; the module is validated again before encoding.
- Static fuel is charged before the growth helper checks capacity and debits the dynamic cost.
- Original functions, globals and types keep their indexes. Stack wrappers
  become the targets of function exports, start and fixed-table elements.
- Unsupported inputs fail explicitly; the CLI does not write partial output.

The diagnostic exports are `__moonwasm_trap_code` and `__moonwasm_trap_site`.
Codes `1`–`5` denote Fuel, memory growth, table growth, stack unit and logical depth failures.

## CLI layout

`moonx` runs wasm packages, while wasmoon is native-only. The CLI is therefore split:

| Entry | Target | Responsibility |
| --- | --- | --- |
| `cmd/instrument` | wasm | File pipeline, moonx-compatible instrumentation |
| `cmd/run` | Linux x86_64 native | Embedded wasmoon execution and trap reporting |

```bash
moon run cmd/instrument --target wasm -- --help
(cd cmd/run && moon run --target native . -- --help)
```

Run only trusted artifacts from the built-in production-v1 pipeline. The marker
identifies the artifact format. The caller verifies provenance and must establish
that FuelGuard produced the artifact before relying on its resource checks.
On Linux x86_64, the process stack soft limit must be at least 8 MiB. The runner
configures a 16 MiB wasmoon fiber stack and accepts up to 100,000 abstract
stack units and 128 logical calls under the S13 tested profile.

```bash
ulimit -s 8192
cd cmd/run
moon run --target native --release . -- ../../_build/hello.fuel.wasm \
  --wasi --allow-import wasi_snapshot_preview1.fd_write --wasi-stdout
```

The default export is `_start`. For named calls, use `--invoke NAME` and one
`--arg VALUE` per numeric argument. WASI Preview 1 functions require both
`--wasi` and an exact `--allow-import`. Stdio inheritance is explicit.
`--timeout-ms` sets a cooperative deadline for each guest call, including core
start. SIGINT and SIGTERM request cancellation. Errors go to stderr and exit
with 1 for execution failures or 2 for input, configuration and environment
errors. See the [S13 evidence](docs/evidence/S13.md) for the tested scope.

## Repository layout

```text
.
├── cmd/
│   ├── instrument/        # wasm + moonx instrumentation entry
│   └── run/               # Linux native runner entry
├── runner/                # portable trap classification and run options
├── fixtures/hello/        # minimal real MoonBit wasm fixture
├── fixtures/workloads/    # three real MoonBit workloads frozen by S01
├── fixtures/demo/         # MoonBit source for the S16 budget demo
├── integration/runtime/  # Linux dual-engine smoke checks
├── integration/corpus/   # named S16 Wasm differential cases
├── integration/generated/ # seeded generator, replay, reducer and Wasm worker
├── integration/acceptance/ # unified gate checks and JSON report
├── scripts/               # e2e/CLI checks and wasm feature inventory
├── docs/                  # requirements, architecture, task breakdown
│   ├── implementation/   # support matrix and environment lock
│   ├── evidence/         # verification records by task slice
│   └── prompts/          # execution prompts by task slice
├── ast.mbt                # private AST traversal helpers
├── fuel_state.mbt         # fuel and trap-code globals
├── fuel_pass.mbt          # fuel metering pass
├── builtin_passes.mbt     # FuelPass and GuardPass wiring
└── pipeline.mbt           # fixed validation pipeline
```

Keep each canonical fixture `.wasm` beside its source and build script under
`fixtures/`. Track these baseline binaries with their sources and record updated
hashes in the relevant evidence file when rebuilding them. Track
`pkg.generated.mbti` for repository packages, including fixture packages, and
review interface changes after running `moon info`.

Keep temporary tools, probes, inventory output, and instrumented copies under
`_build/`. Git ignores that directory along with `target/` and `.mooncakes/`.

## Development

Run the S16 named corpus and MoonBit demo on x86_64 Linux with the pinned
engines. See the [reproduction guide](integration/corpus/README.md).

Run the unified acceptance entry with `python3 -B integration/acceptance/check.py`.
See the [acceptance guide](integration/acceptance/README.md) for gate groups,
JSON evidence, and generated-case replay.

Before submitting changes:

```bash
moon info
moon fmt
moon check --target wasm --deny-warn
moon test --target wasm
moon fmt --check
```

The wasm suite currently covers configuration, input policy, AST rewriting, fuel
injection, determinism, and CLI failure behavior. The end-to-end scripts exercise
a real MoonBit `--target wasm` artifact.
The [Linux runtime checks](integration/runtime/README.md) run the S01 workload
binaries and the instrumented hello fixture on wasmoon and Wasmtime.

Windows native tests are not supported: starshine's native trace backend uses
`gettimeofday`, which is unavailable in the current MSVC environment.

## Limitations

- Stack units are abstract. Runtime stack and depth protection is verified under the pinned engines and tested settings.
- The Linux runner uses wasmoon 0.18.0 and reports resource codes and sites
  from the live Store before discarding a trapped instance.
- Performance and public release gates are pending.
- The tool does not provide instruction-level gas equivalence with Wasmtime.
- The tool is not a sandbox and does not protect against malicious host imports.

## Roadmap

- [x] Prototype input checks, Pass API, validation pipeline and P0 i64 FuelPass
- [x] Prototype instrument CLI and real MoonBit fixture
- [x] S01 production-v1 feature matrix, provisional input caps, three real workloads
- [x] Independent dual-runtime harness (S02, Linux environment verified)
- [x] Versioned weighted blocks and checked dynamic costs
- [x] S08 memory and externref table growth guards
- [x] S09 production-v1 input limits and explicit import policy
- [x] S10 typed stack layout audit
- [x] S11 pre-call stack limits and export/start/fixed-table entry wrappers
- [x] S12 integrated Fuel/Growth/Stack pipeline and invariant audit
- [x] S13 Linux wasmoon runner, trap diagnostics and instance retirement
- [x] S14 production CLI, deterministic manifest and original instruction site mapping
- [x] S15 recoverable output publication and pair verification
- [x] S16 named dual-engine corpus and MoonBit budget demo
- [x] S17 reproducible generated corpus and unified acceptance
- [ ] Full-protection benchmark gates
- [ ] Package migration, moonx verification and release preparation

See the [v3 implementation plan](docs/07_任务分片_MoonWasm_Instrument.md).
Completed prototype tasks do not certify the v3 implementation.

## Documentation

- [Requirements](docs/05_需求定稿_MoonWasm_Instrument.md)
- [Architecture](docs/06_架构设计_MoonWasm_Instrument.md)
- [Task breakdown](docs/07_任务分片_MoonWasm_Instrument.md)
- [Review response and decisions](docs/08_官方反馈与升级决策.md)
- [Verification and release gates](docs/09_验证与验收计划.md)
- [Upstream references and performance decisions](docs/10_成熟项目参考与性能决策.md)
- [Acceptance report template](docs/11_验收报告模板.md)
- [FuelGuard high-performance implementation design](docs/12_FuelGuard高性能实现方案.md)
- [Task prompts and execution guide](docs/13_任务提示词使用指南.md)
- [production-v1 support matrix](docs/implementation/support-matrix.md)
- [Environment lock, versions and migration](docs/implementation/environment-lock.md)
- [S01 evidence](docs/evidence/S01.md)

## License

Apache-2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY.md](THIRD_PARTY.md).

The project references the instrumentation ideas of
[paritytech/wasm-instrument](https://github.com/paritytech/wasm-instrument),
[Binaryen](https://github.com/WebAssembly/binaryen), and Wasmtime/Wasmer without
copying their code. Parsing, validation, and encoding are provided by
[starshine](https://github.com/jtenner/starshine-mb).
