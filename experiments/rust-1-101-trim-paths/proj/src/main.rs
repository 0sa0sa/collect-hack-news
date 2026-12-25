use std::env;
use std::hint::black_box;

fn main() {
    let mode = env::args().nth(1).unwrap_or_default();
    match mode.as_str() {
        // Panic inside the helper crate: the message carries the source location.
        "panic" => println!("{}", helper::checked_div(1, black_box(0))),
        // The paths file!() expands to, in this crate and in the helper crate.
        "where" => println!("main: {}\nhelper: {}", file!(), helper::where_am_i()),
        // Normal work; the sanity check compares this number.
        _ => println!("checksum = {}", helper::checksum(black_box(1_000_000))),
    }
}
