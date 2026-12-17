fn main() {
    let mut x = 1i64;
    let mut y = 2i64;
    let mut m = &mut x;
    let r = &*m;
    let r2 = r;
    m = &mut y;
    x = 5i64;
    println!("{} {}", *r2, *m);
}
