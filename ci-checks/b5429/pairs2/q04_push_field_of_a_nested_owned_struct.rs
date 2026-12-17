struct R<'a> {
    p: &'a i64,
    n: i64,
}

struct O<'a> {
    r: R<'a>,
}

fn inner_p<'a>(o: O<'a>) -> &'a i64 {
    return o.r.p;
}

fn main() {
    let mut x = 3i64;
    let mut w = Vec::<&i64>::new();
    w.push(inner_p(O { r: R { p: &x, n: 1i64 } }));
    x = 5i64;
    println!("{}", w.len());
}
