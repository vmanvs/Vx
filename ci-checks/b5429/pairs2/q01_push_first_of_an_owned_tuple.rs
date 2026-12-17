fn first_of<'a>(t: (&'a i64, i64)) -> &'a i64 {
    return t.0;
}

fn main() {
    let mut x = 3i64;
    let mut w = Vec::<&i64>::new();
    w.push(first_of((&x, 1i64)));
    x = 5i64;
    println!("{}", w.len());
}
