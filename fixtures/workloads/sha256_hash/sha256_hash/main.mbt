///|
fn main {
  let data = Bytes::makei(4096, i => {
    if i % 3 == 0 {
      b'F'
    } else if i % 3 == 1 {
      b'G'
    } else {
      b'!'
    }
  })
  let mut round = 0
  let mut checksum : Int32 = 0
  let mut hex = ""
  while round < 32 {
    let digest = @crypto.sha256(data)
    let mut index = 0
    while index < digest.length() {
      checksum = checksum + digest[index].to_int()
      index = index + 1
    }
    hex = @crypto.bytes_to_hex_string(digest)
    round = round + 1
  }
  println("sha256 rounds=32 bytes=4096 checksum=" + checksum.to_string())
  println(hex)
}
