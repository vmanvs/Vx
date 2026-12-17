struct R<'a> {
    p: &'a i64,
    n: i64,
}

struct H<'a> {
    p: &'a i64,
}

fn get_p<'a>(q: R<'a>) -> &'a i64 {
    return q.p;
}

fn main() {
    let mut x = 3i64;
    let h = H { p: get_p(R { p: &x, n: 1i64 }) };
    x = 5i64;
    println!("{}", *h.p);
}
