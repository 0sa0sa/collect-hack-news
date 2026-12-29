// Game of Life: same work as life.dh, hand-written JavaScript (Int32Array grids).
const W = 128, H = 128, GENS = 100;
let cur = new Int32Array(W * H), nxt = new Int32Array(W * H);
let seed = 12345;
for (let k = 0; k < W * H; k++) {
  seed = (seed * 1103 + 12345) % 65536;
  cur[k] = (seed >> 7) % 3 === 0 ? 1 : 0;
}
for (let g = 0; g < GENS; g++) {
  for (let i = 0; i < H; i++) {
    const up = ((i + H - 1) % H) * W, me = i * W, dn = ((i + 1) % H) * W;
    for (let j = 0; j < W; j++) {
      const l = (j + W - 1) % W, r = (j + 1) % W;
      const s = cur[up + l] + cur[up + j] + cur[up + r] + cur[me + l] + cur[me + r] + cur[dn + l] + cur[dn + j] + cur[dn + r];
      const c = cur[me + j];
      nxt[me + j] = (s === 3 || (c === 1 && s === 2)) ? 1 : 0;
    }
  }
  const t = cur; cur = nxt; nxt = t;
}
let pop = 0, chk = 0;
for (let k = 0; k < W * H; k++) {
  pop += cur[k];
  chk = (chk * 31 + cur[k] * (k % 97 + 1)) % 1000003;
}
console.log(`life W=${W} H=${H} gens=${GENS} pop=${pop} chk=${chk}`);
