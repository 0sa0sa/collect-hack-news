// Particles: same work as particles.dh, hand-written JavaScript.
const N = 160, STEPS = 150;
const ps = [];
for (let i = 0; i < N; i++) {
  ps.push({
    x: ((i * 37) % 101) / 101.0,
    y: ((i * 61) % 103) / 103.0,
    vx: (((i * 17) % 11) - 5) / 1024.0,
    vy: (((i * 23) % 13) - 6) / 1024.0,
  });
}
const G = 1.0 / 65536.0, EPS = 1.0 / 1024.0, DT = 1.0 / 4.0;
for (let s = 0; s < STEPS; s++) {
  for (let i = 0; i < N; i++) {
    const a = ps[i];
    let ax = 0, ay = 0;
    for (let j = 0; j < N; j++) {
      if (j !== i) {
        const b = ps[j];
        const dx = b.x - a.x, dy = b.y - a.y;
        const inv = G / (dx * dx + dy * dy + EPS);
        ax += dx * inv;
        ay += dy * inv;
      }
    }
    a.vx += ax * DT;
    a.vy += ay * DT;
  }
  for (let i = 0; i < N; i++) {
    const a = ps[i];
    a.x += a.vx * DT;
    a.y += a.vy * DT;
    if (a.x < 0) { a.x = -a.x; a.vx = -a.vx; }
    if (a.x > 1) { a.x = 2 - a.x; a.vx = -a.vx; }
    if (a.y < 0) { a.y = -a.y; a.vy = -a.vy; }
    if (a.y > 1) { a.y = 2 - a.y; a.vy = -a.vy; }
  }
}
let chk = 0;
for (let i = 0; i < N; i++) {
  const qx = Math.trunc(ps[i].x * 1000000.0), qy = Math.trunc(ps[i].y * 1000000.0);
  chk = (chk * 31 + qx) % 1000003;
  chk = (chk * 31 + qy) % 1000003;
}
console.log(`particles N=${N} steps=${STEPS} chk=${chk}`);
