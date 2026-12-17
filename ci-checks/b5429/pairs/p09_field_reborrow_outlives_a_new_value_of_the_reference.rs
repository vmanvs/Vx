struct S {
    a: i64,
}

fn main() {
    let mut s = S { a: 1i64 };
    let mut t = S { a: 2i64 };
    let mut m = &mut s;
    let r = &m.a;
    m = &mut t;
    s.a = 5i64;
    println!("{} {}", *r, m.a);
}
