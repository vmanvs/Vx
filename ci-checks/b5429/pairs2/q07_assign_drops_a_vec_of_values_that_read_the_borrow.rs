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
    let mut w = Vec::<Printer>::new();
    w.push(Printer { r: &x });
    x = 7i64;
    w = Vec::<Printer>::new();
    println!("{}", w.len());
}
