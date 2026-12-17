fn main() {
    let mut x = 1i64;
    let mut m = &mut x;
    let s = &mut *m;
    m = s;
    *m = 2i64;
    *s = 3i64;
    *m = 4i64;
    println!("{}", x);
}
