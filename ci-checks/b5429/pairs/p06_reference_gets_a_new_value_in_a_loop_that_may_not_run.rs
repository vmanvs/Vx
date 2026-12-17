fn f(k: i64) -> i64 {
    let mut x = 1i64;
    let y = 2i64;
    let mut r = &x;
    x = 5i64;
    let mut i = 0i64;
    while i < k {
        r = &y;
        i = i + 1i64;
    }
    return *r;
}

fn main() {
    println!("{}", f(0i64));
}
