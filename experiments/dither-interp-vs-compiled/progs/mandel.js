// Mandelbrot: same work as mandel.dh, hand-written JavaScript (plain numbers = f64).
const W = 400, H = 300, MAXIT = 400;
function mbrot(x0, y0) {
  let x = 0, y = 0, x2 = 0, y2 = 0, it = 0;
  while (it < MAXIT && x2 + y2 <= 4) {
    y = 2 * x * y + y0;
    x = x2 - y2 + x0;
    x2 = x * x;
    y2 = y * y;
    it++;
  }
  return it;
}
let sum = 0, chk = 0;
for (let i = 0; i < H; i++) {
  const y0 = i * 2.0 / H - 1.0;
  for (let j = 0; j < W; j++) {
    const x0 = j * 3.0 / W - 2.0;
    const q = mbrot(x0, y0);
    sum += q;
    chk = (chk * 31 + q) % 1000003;
  }
}
console.log(`mandel W=${W} H=${H} maxit=${MAXIT} sum=${sum} chk=${chk}`);
