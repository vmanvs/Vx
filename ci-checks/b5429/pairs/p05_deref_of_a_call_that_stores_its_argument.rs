fn g<'a>(w: &mut Vec<&'a i64>, m: &'a i64) -> &'a i64 {
    w.push(m);
    return m;
}

fn main() {
    let mut x = 3i64;
    let mut w = Vec::<&i64>::new();
    let a = *g(&mut w, &x);
    x = 5i64;
    println!("{} {}", a, w.len());
}
