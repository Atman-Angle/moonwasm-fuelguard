# Project Agents.md Guide

This is a [MoonBit](https://docs.moonbitlang.com) project.

## MoonWasm Instrument rules

- The authoritative target architecture is `docs/06_架构设计_MoonWasm_Instrument.md` v3; requirements and release gates are docs 05 and 09. These specify planned production behavior, not current implementation status.
- Implement FuelGuard analysis and P0/P1/P2 code generation in MoonBit according to docs 12. Docs 10 is reference-only; do not delegate production metering/stack/growth rewriting to wasm-instrument, Binaryen or another external backend. Declared codec/validator dependencies and independent test tools remain allowed.
- Keep the instrumentation core independent from every host runtime. `cmd/instrument` remains wasm/moonx-compatible; `cmd/run` is Linux native and owns the wasmoon adapter.
- Wasmtime is required as an independent test runtime, not a second product runner. Windows native, wasm5, browsers, GC, component model and multiple memories/tables are out of scope.
- Apply the explicit production-v1 feature allowlist. Decoder acceptance is not instrumentation support; unsupported instructions and mutable/escaping funcref tables must fail explicitly.
- Instrumentation must not add imports. Preserve existing numeric indexes; planned export/start/element target rewrites for stack wrappers require reference coverage tests.
- The target pipeline is analysis/plan -> Fuel -> Growth -> Stack. Validate every pass output and validate again before encoding; independently validate encoded bytes in integration tests.
- Fuel uses versioned weighted metered blocks and checked i64 dynamic costs. Never trade away charging semantics, overflow checks or validation for benchmark results.
- Stack checks reserve shared versioned costs C before original calls; statically audit each layout's A <= C including generated locals/helpers/wrappers, without extra helper budget events. An entry-only depth counter is not a complete stack limiter. Discard instances after traps.
- Benchmark inline/helper/hybrid candidates under identical semantics on both engines. Freeze the default using tuning data; independent acceptance data only confirms it. Measure full protection including lifecycle/start work and applicable hot calls as well as fuel-only. Release gates in docs 09 are mandatory; no unmeasured best-performance or production-ready claims.
- Treat third-party Pass combinations as experimental. Do not silently attach production guarantees to them.
- Do not claim Fuel v3, Stack, Growth, runtime execution or cross-runtime behavior works until tests prove it. Keep README status separate from design targets.
- Existing coarse Fuel code is a migration baseline, not v3 completion. Model/ABI changes require versioning, migration notes and reproducible evidence.

You can browse and install extra skills here:
<https://github.com/moonbitlang/skills>

## Task slices

- For S01–S23, use [the task plan](docs/07_任务分片_MoonWasm_Instrument.md) for scope, dependencies, and acceptance. Consult the relevant architecture and validation sections as needed. Preserve existing work and verify prerequisites against the code and evidence.
- Choose the implementation and checks appropriate to the slice. Record results and blockers in `docs/evidence/Sxx.md`, then update the task status. Mark a slice done only when its acceptance conditions are met.
- Use PowerShell on Windows and run Linux checks in a confirmed Linux environment. Commits, pushes, releases, and submissions require a separate request.

## Project Structure

- MoonBit packages are organized per directory; each directory contains a
  `moon.pkg` file listing its dependencies. Each package has its files and
  blackbox test files (ending in `_test.mbt`) and whitebox test files (ending in
  `_wbtest.mbt`).

- In the toplevel directory, there is a `moon.mod` file listing module
  metadata.

## Coding convention

- MoonBit code is organized in block style, each block is separated by `///|`,
  the order of each block is irrelevant. In some refactorings, you can process
  block by block independently.

- Try to keep deprecated blocks in file called `deprecated.mbt` in each
  directory.

## Tooling

- `moon fmt` is used to format your code properly.

- `moon ide` provides project navigation helpers like `peek-def`, `outline`, and
  `find-references`. See $moonbit-agent-guide for details.

- `moon info` is used to update the generated interface of the package, each
  package has a generated interface file `.mbti`, it is a brief formal
  description of the package. If nothing in `.mbti` changes, this means your
  change does not bring the visible changes to the external package users, it is
  typically a safe refactoring.

- In the last step, run `moon info && moon fmt` to update the interface and
  format the code. Check the diffs of `.mbti` file to see if the changes are
  expected.

- Run `moon test` to check tests pass. MoonBit supports snapshot testing; when
  changes affect outputs, run `moon test --update` to refresh snapshots.

- Prefer `assert_eq` or `assert_true(pattern is Pattern(...))` for results that
  are stable or very unlikely to change. For snapshot tests that record
  structured debugging output, derive `Debug` and use `debug_inspect`, rather
  than deriving `Show` for debugging. For solid, well-defined results (e.g.
  scientific computations), prefer assertion tests. You can use
  `moon coverage analyze > uncovered.log` to see which parts of your code are
  not covered by tests.
