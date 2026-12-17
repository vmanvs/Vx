fn f(c: bool) -> i64 {
    let mut x1 = 7i64;
    let mut x2 = 1i64;
    let m = 0i64;
    let mut m = &mut x2;
    let r5 = &*m;
    if c {
        m = &mut x1;
    }
    *m = 4i64;
    return *r5;
}

fn main() {
    println!("{}", f(true));
}
