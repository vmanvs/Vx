struct R<'a> {
    p: &'a i64,
    n: i64,
}

struct H<'a> {
    p: &'a i64,
}

impl<'a> H<'a> {
    fn set(&mut self, x: &'a i64) {
        self.p = x;
    }
}

fn get_p<'a>(q: R<'a>) -> &'a i64 {
    return q.p;
}

fn main() {
    let mut x = 3i64;
    let z = 0i64;
    let mut h = H { p: &z };
    h.set(get_p(R { p: &x, n: 1i64 }));
    x = 5i64;
    println!("{}", *h.p);
}
