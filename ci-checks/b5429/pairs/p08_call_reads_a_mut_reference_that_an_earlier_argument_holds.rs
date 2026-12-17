fn g(a: &mut i64, b: bool) {
    if b {
        *a = 1i64;
    }
}

fn main() {
    let mut x = 5i64;
    let m = &mut x;
    g(m, *m == 5i64);
    println!("{}", x);
}
