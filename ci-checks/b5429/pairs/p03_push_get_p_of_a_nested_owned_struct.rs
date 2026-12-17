struct R<'a> {
    p: &'a i64,
    n: i64,
}

fn wrap<'a>(q: R<'a>) -> R<'a> {
    return q;
}

fn get_p<'a>(q: R<'a>) -> &'a i64 {
    return q.p;
}

fn main() {
    let mut x = 3i64;
    let mut w = Vec::<&i64>::new();
    w.push(get_p(wrap(R { p: &x, n: 1i64 })));
    x = 5i64;
    println!("{}", w.len());
}
