# Fuel v2

Fuel v2 is the default metering model used by the production profile. It
charges weighted spans of Wasm instructions before execution reaches the span.
Dynamic operations such as memory growth, table growth, and bulk operations
also charge a checked i64 amount at the original operation.

## Span boundaries

| Wasm construct | Boundary rule |
| --- | --- |
| Function entry | Starts at the first chargeable instruction |
| `if` | Charges the instruction itself, then starts non-empty branches and the merge point as needed |
| `loop` | Charges the loop instruction and starts a span at the loop body entry; back edges charge again |
| `block` | Sequential entry may remain in the current span; branch-referenced exits start a new span |
| `br`, `br_if`, `br_table`, `return`, `unreachable` | Charge the instruction and end the current span |
| Calls, trapping operations, `grow`, and bulk operations | Include the static cost in the span and charge dynamic cost at the operation |

The first instruction of a span supplies its diagnostic site. `else` and `end`
do not consume a site number. A static charge failure reports code `1` and the
span's first site. A dynamic charge failure reports the original operation's
site.

## Configuration

The initial fuel budget is a positive i64 value. The CLI accepts
`--cost-model fuel-v2` and the default production profile selects the same
model. The output marker and manifest identify the model and code layout so a
consumer can reject an artifact it does not understand.

Static weights and dynamic coefficients are part of the versioned FuelGuard
contract. Changes to them require a new model identifier and a new artifact.
The checked-in fingerprint in [fuel-v2.sha256](fuel-v2.sha256) covers the
model source and this document.

## Diagnostics

FuelGuard exports `__moonwasm_trap_code` and `__moonwasm_trap_site` for the
production artifact. Fuel exhaustion uses code `1`; memory growth, table
growth, stack-unit, and logical-depth failures use codes `2` through `5`.
Use the original module together with the protected module and manifest when
resolving a site.
