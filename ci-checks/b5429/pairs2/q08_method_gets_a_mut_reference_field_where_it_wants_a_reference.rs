struct Q<'a> {
    m: &'a mut i64,
    n: i64,
}

impl<'a> Q<'a> {
    fn set(&mut self, x: &i64) {
        self.n = *x;
    }
}

fn main() {
    let mut x = 1i64;
    let mut q = Q { m: &mut x, n: 0i64 };
    q.set(q.m);
    println!("{}", q.n);
}
