///|
const DOCUMENT : String =
  #|{
  #|  // JSON5 comment, trailing commas and single quotes are all legal here.
  #|  name: 'FuelGuard support matrix',
  #|  version: 3,
  #|  ratio: 0.125,
  #|  exponent: 1.5e3,
  #|  negative: -42,
  #|  flags: [true, false, null,],
  #|  nested: {
  #|    unicode: 'Huizhou \u0041 \u60e0',
  #|    escapes: 'line\nbreak\ttab',
  #|    matrix: [[1, 2, 3], [4, 5, 6], [7, 8, 9],],
  #|  },
  #|  items: [
  #|    { id: 1, label: 'alpha', weight: 1.25, },
  #|    { id: 2, label: 'beta', weight: -2.5, },
  #|    { id: 3, label: 'gamma', weight: 3.75, },
  #|  ],
  #|}

///|
fn main {
  let mut round = 0
  let mut checksum = 0
  while round < 200 {
    let value = @json5.parse(DOCUMENT) catch {
      error => {
        println(error.to_string())
        return
      }
    }
    let text = value.stringify()
    checksum = checksum + text.length()
    round = round + 1
  }
  println("json5 rounds=200 checksum=" + checksum.to_string())
}
