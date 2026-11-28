# Supported WebAssembly Input

FuelGuard accepts a bounded WebAssembly subset. An instruction supported by
the binary decoder is not necessarily supported by the production
instrumentation pipeline. Inputs outside the scope below fail explicitly.

| Area | Production support |
| --- | --- |
| Numeric and control-flow instructions | Supported scalar WebAssembly instructions and structured control flow |
| Memories and tables | At most one defined wasm32 memory and one internal table. Supply the corresponding resource limit when present |
| Function references | Fixed internal function tables with supported static references |
| External references | Internal externref table with supported reference and table operations |
| Imports | Function imports explicitly allowed by exact module and field name |
| Resource passes | Fuel, memory/table growth, abstract stack units, and logical call depth |
| Binary validation | The pipeline validates the input, each pass output, and the final module before encoding |

The maximum production input size is 4 MiB.

The production profile rejects SIMD and v128, GC types and instructions,
component-model modules, multiple memories or tables, shared memory, threads
and atomics, tail calls, exception handling, stack switching, mutable or
escaping function-reference tables, and unsupported reference forms.

FuelGuard does not restrict host imports, elapsed wall-clock time, file access,
or network access. It is not a security sandbox. See the root
[README](../README.md) for installation and an instrumentation example.
