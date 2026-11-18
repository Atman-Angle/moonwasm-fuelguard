///|
const RECURSIVE_PROGRAM : String =
  #|(begin
  #|  (define fib
  #|    (lambda (n)
  #|      (if (< n 2)
  #|        n
  #|        (+ (fib (- n 1)) (fib (- n 2))))))
  #|  (fib 18))

///|
const LINEAR_PROGRAM : String =
  #|(begin
  #|  (define count
  #|    (lambda (n)
  #|      (if (= n 0)
  #|        0
  #|        (count (- n 1)))))
  #|  (count 400))

///|
fn run(program : String) -> Unit {
  let value = @lisp_interpreter.eval(program) catch {
    error => {
      println(error.to_string())
      return
    }
  }
  println(value.to_string())
}

///|
fn main {
  run(RECURSIVE_PROGRAM)
  run(LINEAR_PROGRAM)
}
