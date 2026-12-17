struct R<'a> {
    p: &'a i64,
    n: i64,
}

fn get_p<'a>(q: R<'a>) -> &'a i64 {
    return q.p;
}

fn main() {
    let mut x = 3i64;
    let r = get_p(R { p: &x, n: 1i64 });
    x = 5i64;
    println!("{}", *r);
}
