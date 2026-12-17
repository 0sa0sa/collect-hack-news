fn add(x:u8,y:u8) /* 合計 */ -> /* あふれ注意 */ u8 { x+y }
use std::fmt::{Debug,Display as /* 別名 */ Show};
fn main() { let total = add(1,2) /* 税抜き */ + add(3,4); }
