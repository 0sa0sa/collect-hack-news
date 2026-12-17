//# fn-sig 1 関数名の前後
fn /* c1 */ f /* c2 */ (x:u8,y:u8) {}
//# fn-sig 2 矢印の前後
fn f(x:u8,y:u8) /* c1 */ -> /* c2 */ u32 { 0 }
//# fn-sig 3 引数リストの先頭・途中・末尾
fn f(/* c1 */ x:u8,y /* c2 */ :u8,z:u8 /* c3 */) {}
//# fn-sig 4 引数名と型のあいだ
fn f(x /* c1 */ : /* c2 */ u8,y:u8) {}
//# fn-sig 5 戻り値の型と本体のあいだの行コメント
fn f(x:u8,y:u8) -> u32 // c1
{ 0 }
//# generics 1 型引数の宣言の中
fn f<A /* c1 */,/* c2 */ B>(x:A,y:B) {}
//# generics 2 トレイト境界の + のまわり
fn f<A: Clone /* c1 */ + /* c2 */ Copy>(x:A,y:A) {}
//# generics 3 where の直後
fn f<A,B>(x:A,y:B) where /* c1 */ A: Clone,B: Copy {}
//# generics 4 where の条件のあいだの行コメント
fn f<A,B>(x:A,y:B)
where
    A: Clone, // c1
    // c2
    B: Copy,
{}
//# generics 5 impl の for の前後
impl<A,B> Tr<A,B> /* c1 */ for /* c2 */ S<A,B> {}
//# types 1 参照の & と型のあいだ
type T = (& /* c1 */ u8,&mut /* c2 */ u8);
//# types 2 かっこで包んだ型の中
type T = (u8,&'static ( /* c1 */ dyn Tr /* c2 */ ));
//# types 3 配列の型の ; のまわり
type T = (u8,[u8 /* c1 */ ; /* c2 */ 4]);
//# types 4 関数ポインターの型
type T = fn(u8,/* c1 */ u8) /* c2 */ -> /* c3 */ u8;
//# types 5 型引数の指定の中
type T = M< /* c1 */ u8,Vec<u8 /* c2 */> >;
//# use 1 as の前後
use a::{x,y /* c1 */ as /* c2 */ z};
//# use 2 波かっこの中の行コメント
use a::{
    // c1
    x,y, // c2
};
//# use 3 入れ子の空の波かっこ
use a::{b::{ /* c1 */ },x,y};
//# use 4 パスの途中
use a:: /* c1 */ {x,y};
//# use 5 セミコロンの前
use a::{x,y} /* c1 */ ;
//# struct-enum 1 フィールドの名前と型のあいだ
struct S { x /* c1 */ : /* c2 */ M<u8,u8>,y:u8 }
//# struct-enum 2 タプル構造体のフィールド
struct S( /* c1 */ u8,/* c2 */ pub /* c3 */ u8);
//# struct-enum 3 列挙子の = のまわり
enum E { A /* c1 */ = /* c2 */ 1,B = 2 }
//# struct-enum 4 構造体リテラルの : のまわり
fn f() { let s = S { x /* c1 */ : /* c2 */ 1,y: 2 }; }
//# struct-enum 5 構造体の更新記法の前後
fn f() { let s = S { x: g(1,2), /* c1 */ .. /* c2 */ d }; }
//# expr 1 let の = のあと（行コメント）
fn f() {
    let x =
        // c1
        g(1,2);
}
//# expr 2 let の型のまわり
fn f() { let x /* c1 */ : /* c2 */ M<u8,u8> /* c3 */ = g(1,2); }
//# expr 3 二項演算子の前後
fn f() { let x = g(1,2) /* c1 */ + /* c2 */ h(1,2); }
//# expr 4 メソッドチェーンの途中の行コメント
fn f() {
    let x = a.b(1,2) // c1
        // c2
        .c(1,2);
}
//# expr 5 単項演算子と as のまわり
fn f() { let x = - /* c1 */ g(1,2) /* c2 */ as /* c3 */ u8; }
//# control 1 if の条件の前後
fn f() { if /* c1 */ g(1,2) /* c2 */ { a() } }
//# control 2 } と else のあいだ
fn f() { if g(1,2) { a() } /* c1 */ else /* c2 */ { b() } }
//# control 3 } と else のあいだの行コメント
fn f() {
    if g(1,2) { a(); }
    // c1
    else { b(); }
}
//# control 4 for の in の前後
fn f() { for x /* c1 */ in /* c2 */ g(1,2) { a(x); } }
//# control 5 ラベルと return
fn f() { 'a: /* c1 */ loop { break /* c2 */ 'a /* c3 */ g(1,2); } }
//# match 1 => の前後
fn f() { match x { A /* c1 */ => /* c2 */ g(1,2), _ => {} } }
//# match 2 ガードのまわり
fn f() { match x { A /* c1 */ if /* c2 */ g(1,2) => {} _ => {} } }
//# match 3 パターンの | のまわり
fn f() { match x { P(1,2) /* c1 */ | /* c2 */ Q(1,2) => {} _ => {} } }
//# match 4 match の対象の前後
fn f() { match /* c1 */ g(1,2) /* c2 */ { _ => {} } }
//# match 5 腕のあいだの行コメント
fn f() {
    match g(1,2) {
        // c1
        A => {} // c2
        // c3
        _ => {}
    }
}
//# closure 1 引数の中
fn f() { let c = | /* c1 */ x,y /* c2 */ | g(x,y); }
//# closure 2 引数と本体のあいだ
fn f() { let c = |x,y| /* c1 */ g(x,y); }
//# closure 3 本体の前の行コメント
fn f() {
    let c = |x,y|
        // c1
        g(x,y);
}
//# closure 4 move のまわり
fn f() { let c = move /* c1 */ |x,y| -> /* c2 */ u8 { g(x,y) }; }
//# closure 5 1 つの式だけの波かっこの中
fn f() { let c = |x,y| { /* c1 */ g(x,y) /* c2 */ }; }
//# misc 1 呼び出しの引数の区切りの前
fn f() { g(1 /* c1 */,2 /* c2 */); }
//# misc 2 タプルパターンの .. のまわり
fn f() { let (x, /* c1 */ .. /* c2 */,y) = g(1,2); }
//# misc 3 属性と項目のあいだ
#[cfg(any(a,b))] /* c1 */ fn f(x:u8,y:u8) {}
//# misc 4 vec! の中
fn f() { let v = vec![ /* c1 */ g(1,2),/* c2 */ 2 ]; }
//# misc 5 添字と ? のまわり
fn f() { let x = a[ /* c1 */ g(1,2) ] /* c2 */ ?; }
