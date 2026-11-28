# Third-party components

This project uses external packages through MoonBit package dependencies. The
packages are not copied into this repository unless explicitly stated.

## FuelGuard codec 0.1.1

- Repository: https://github.com/Atman-Angle/fuelguard-wasm-codec
- Mooncakes module: `Atman-Angle/fuelguard-codec@0.1.1`
- Used for WebAssembly decoding, validation, encoding, filesystem access, and
  structured AST types.
- The package is a compatibility subset derived from Starshine 0.3.0 and
  carries its source notices and applicable Apache-2.0 and MIT terms.

FuelGuard consumes the published compatibility package directly. The package
manager obtains its fixed source archive and notices from Mooncakes, so a clean
installation does not depend on local patch application.

## MoonBit libraries

- `moonbitlang/core` is provided by the MoonBit toolchain under Apache-2.0.
- `moonbitlang/async@0.22.4` and `moonbitlang/x@0.5.1` are core module
  dependencies declared under Apache-2.0. The Linux runner workspace also
  resolves `moonbitlang/x@0.5.5`, whose package carries a separate bcrypt notice.
- `marianoguerra/uri@0.1.2` is an Apache-2.0 transitive dependency of the
  Linux runner.

## Linux runner dependencies

`Milky2018/wasmoon@0.18.0`, `Milky2018/wasm_core@0.18.0` and the
transitive Milky2018 modules at 0.18.0 declare Apache-2.0 in their package
manifests. The shared upstream license is in the
[wasmoon repository](https://github.com/Milky2018/wasmoon/blob/main/LICENSE).
The wasmoon archive also carries `wasi_http/wit/LICENSE.md`.

The FuelGuard source package includes the project license and applicable
source-package notices for the checked-in WebAssembly fixtures. The MoonBit core
files are `docs/licenses/moonbit-core-NOTICE.txt` and
`docs/licenses/moonbit-core-LICENSE.txt`. The pinned starshine source-package
files are `docs/licenses/starshine-0.3.0-LICENSE.txt` and
`docs/licenses/starshine-0.3.0-NOTICE.txt`. The package manager obtains the
third-party archives separately, so those copies do not replace the complete
dependency archives.

## Design references

FuelGuard references instrumentation and runtime design ideas from
[wasm-instrument](https://github.com/paritytech/wasm-instrument) (MIT or Apache-2.0),
[Binaryen](https://github.com/WebAssembly/binaryen) (Apache-2.0),
[Wasmtime](https://github.com/bytecodealliance/wasmtime) (Apache-2.0 with LLVM exception),
and [Wasmer](https://github.com/wasmerio/wasmer) (MIT). FuelGuard implements
its instrumentation passes in MoonBit.
