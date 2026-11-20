# FuelGuard acceptance

Use an x86_64 Linux checkout with Python 3.10+, the MoonBit toolchain, and the
pinned [runtime tools](../runtime/README.md). On WSL2, put the checkout and its
build directory on the Linux filesystem. The correctness group also builds the
native runner and uses `cc` and `prlimit`. The delivery group runs real
EACCES/ENOSPC tests as root in a private mount namespace using util-linux.

```bash
python3 -B integration/acceptance/check.py
python3 -B integration/acceptance/check.py --group generated --group rejections
```

The default selects all gates. Select groups with repeated `--group` arguments.
The default layout is P0 with `fuel-v1`. To verify the S27 candidate and its
frozen differential reference, run the same selected groups with each layout:

```bash
python3 -B integration/acceptance/check.py --codegen join-span-cached \
  --group correctness --group generated --group rejections --out _build/s27/cached
python3 -B integration/acceptance/check.py --codegen join-span \
  --group correctness --group generated --group rejections --out _build/s27/reference
```

Both v1.2 reports run the dual-layout span oracle and verify the named cases
and A14 against the layout named in the report. They also check three fresh
CLI builds of the frozen F1 input per layout.

| Group | Gates |
| --- | --- |
| `correctness` | A01–A13, A16, A23 |
| `generated` | A14 |
| `rejections` | A15 |
| `delivery` | A21 |
| `performance` | A17–A20, pending their implementation |
| `release` | A22 and A24, pending packaging and final independent replay |

Each run creates a directory below `_build/s17/`. Use `--out` with a new
directory to choose its location. `report.json` has the candidate source
hashes, tool versions, gate results, commands, exit codes, and evidence digests.
Checks with raw artifacts receive their own directories inside the report run,
so later runs retain the earlier case files.
The top-level `status` and exit code refer to the selected groups. `overall`
refers to all 24 gates. Exit 0 means every selected gate passed, exit 1 means a
selected check failed, and exit 2 means setup blocked execution or a selected
gate is pending. Failures take precedence over blocked and pending gates.

## Generated corpus

A14 uses seed `170026` for v1 and seed `270019` for v1.2, with recipes
`g00000`–`g09999`. Generated and mutated
recipes cover arithmetic, multi-value branches, loops, recursion, fixed-table
indirect calls, passive data and bulk memory, externref tables, and
deliberate Fuel/growth limits. Each mutation changes a guest operand, operation,
or table/control-flow arrangement. The recipes compute expected values and trap
coordinates in Python. The MoonBit worker uses the same decode, built-in
production pipeline, and encode APIs as the CLI. A15 exercises the actual file
CLI, including its no-publication contract and the SIMD refusals.
The v1.2 set adds low-budget Barrier and unique-fallthrough families. It
checks the actual v1.2 marker of each validated artifact and requires the
frozen input-set SHA-256 to match.

Each accepted recipe must have a distinct encoded input SHA-256. Both original
and protected binaries are independently validated by wasm-tools and exercised
in wasmoon and Wasmtime. The WAST assertions check deterministic results,
controlled code/site and state prefix where applicable. Timeout prevents a pass.
A failed shard retains its script and streams. For a failure with a usable case
coordinate, the runner replays and attempts grammar reduction of that case.

`generated/cases.jsonl` maps each input hash to its recipe, output hash,
expected/verified observations, and raw artifacts. `generated/summary.json`
gives independent stage totals and a stable digest of the sorted input hashes.
The shard command ledger records the actual batched worker argv. Per-case worker
argv in `cases.jsonl` is the equivalent individual replay. A15 evidence lives in
`rejected/` and has its own counts.

```bash
# Recreate one input and execute both versions in both engines.
python3 -B integration/generated/check.py replay --seed 170026 --index 19

# Reproduce and shrink a failing recipe. View reduction.json and the probe WASTs.
python3 -B integration/generated/check.py minimize --seed 170026 --index 19
python3 -B integration/generated/check.py replay --recipe path/to/recipe.json
```

The standalone `run --limit N` command can smoke-test fewer than 10,000
inputs. A passing short run reports `NOT_RUN` for A14 and exits 2. The unified
entry tests its failure path with `--group generated --inject-failure`, which
executes a one-case negative control and deliberately changes the protected
result assertion. That run cannot satisfy A14.

Run `python3 -B integration/acceptance/self_test.py` to exercise the successful
group, failed assertion, missing tool and pending-gate exit paths, then replay
the reduced counterexample with and without the injected expectation. The
self-test also verifies that an outer timeout cleans up a nested subprocess.
