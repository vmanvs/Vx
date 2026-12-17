struct Q<'a> {
    p: &'a i64,
    n: i64,
}

impl<'a> Q<'a> {
    fn set(&mut self, x: &i64) {
        self.n = *x + 1i64;
    }
}

fn main() {
    let z = 0i64;
    let mut q = Q { p: &z, n: 1i64 };
    q.p = &q.n;
    q.set(q.p);
    println!("{}", q.n);
}
