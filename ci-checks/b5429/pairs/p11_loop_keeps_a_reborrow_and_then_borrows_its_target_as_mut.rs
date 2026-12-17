fn main() {
    let mut x = 1i64;
    let mut y = 2i64;
    let z = 0i64;
    let mut m = &mut x;
    let mut keep = &z;
    let mut i = 0i64;
    while i < 2i64 {
        *m = 3i64;
        keep = &*m;
        m = &mut y;
        i = i + 1i64;
    }
    println!("{}", *keep);
}
