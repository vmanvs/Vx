struct Printer<'a> {
    r: &'a i64,
}

impl<'a> Drop for Printer<'a> {
    fn drop(&mut self) {
        println!("{}", *self.r);
    }
}

fn main() {
    let z = 0i64;
    let mut x = 1i64;
    let mut p = Printer { r: &x };
    x = 7i64;
    p = Printer { r: &z };
    println!("{}", *p.r);
}
