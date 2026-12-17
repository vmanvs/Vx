struct Printer<'a> {
    r: &'a i64,
}

impl<'a> Drop for Printer<'a> {
    fn drop(&mut self) {
        println!("{}", *self.r);
    }
}

fn main() {
    let mut x = 1i64;
    let mut y = 2i64;
    let mut m = &mut x;
    let p = Printer { r: &*m };
    m = &mut y;
    x = 7i64;
    *m = 3i64;
}
