fn f(k: i64) -> i64 {
    let mut x1 = 7i64;
    let mut x2 = 1i64;
    let mut m = &mut x2;
    let r5 = &*m;
    let mut i = 0i64;
    while i < k {
        m = &mut x1;
        i = i + 1i64;
    }
    *m = 4i64;
    return *r5;
}

fn main() {
    println!("{}", f(0i64));
}
