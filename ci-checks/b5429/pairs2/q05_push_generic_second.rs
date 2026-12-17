fn second<T>(a: T, b: T) -> T {
    return b;
}

fn main() {
    let mut x = 3i64;
    let y = 4i64;
    let mut w = Vec::<&i64>::new();
    w.push(second(&y, &x));
    x = 5i64;
    println!("{}", w.len());
}
