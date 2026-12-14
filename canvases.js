// 2D çizimler: lidar radarı, yapay ufuk, drone'un zihnindeki harita (açık palet).

const DIRV = { K: [0, 1], D: [1, 0], G: [0, -1], B: [-1, 0] };
const REL_ANG = { ILERI: 0, SAG: -Math.PI / 2, GERI: Math.PI, SOL: Math.PI / 2 };
const INK = '#1d1d1f', INK3 = '#86868b', HAIR = 'rgba(0,0,0,.07)', BLUE = '#0071e3';
const FONT = '"InterVar", "Segoe UI", sans-serif';

function fit(canvas) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
  }
  const g = canvas.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  return [g, w, h];
}

// ───────────────────────────── RADAR
export class Radar {
  constructor(canvas, range) { this.c = canvas; this.range = range; this.d = null; this.open = null; }
  set(d) { this.d = d; }
  setOpen(o) { this.open = o; }
  draw() {
    const [g, w, h] = fit(this.c);
    if (!w) return;
    const cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2 - 16;
    const sc = (d) => R * Math.sqrt(Math.min(d, this.range) / this.range);
    g.clearRect(0, 0, w, h);

    g.lineWidth = 1;
    for (const d of [0.5, 1, 2, 4, 8]) {
      g.strokeStyle = d === 8 ? 'rgba(0,0,0,.10)' : HAIR;
      g.beginPath(); g.arc(cx, cy, sc(d), 0, Math.PI * 2); g.stroke();
    }
    g.strokeStyle = HAIR;
    g.beginPath(); g.moveTo(cx - R, cy); g.lineTo(cx + R, cy); g.moveTo(cx, cy - R); g.lineTo(cx, cy + R); g.stroke();
    g.fillStyle = INK3; g.font = `500 9.5px ${FONT}`; g.textAlign = 'left'; g.textBaseline = 'middle';
    for (const d of [1, 2, 4]) { const r = sc(d); g.fillText(`${d} m`, cx + 3, cy - r + 7); }

    if (this.d) {
      const N = this.d.length;
      g.beginPath();
      for (let i = 0; i <= N; i++) {
        const k = i % N, a = -Math.PI / 2 - k * (2 * Math.PI / N), r = sc(this.d[k]);
        const x = cx + r * Math.cos(a), y = cy + r * Math.sin(a);
        i ? g.lineTo(x, y) : g.moveTo(x, y);
      }
      g.fillStyle = 'rgba(0,113,227,.09)'; g.fill();
      g.strokeStyle = BLUE; g.lineWidth = 1.4; g.lineJoin = 'round'; g.stroke();
      for (let i = 0; i < N; i++) {
        const d = this.d[i];
        if (d >= this.range - 0.05) continue;
        const a = -Math.PI / 2 - i * (2 * Math.PI / N), r = sc(d);
        g.fillStyle = d < 0.75 ? '#ff3b30' : BLUE;
        g.beginPath(); g.arc(cx + r * Math.cos(a), cy + r * Math.sin(a), 1.6, 0, Math.PI * 2); g.fill();
      }
    }
    // drone
    g.fillStyle = INK;
    g.beginPath(); g.moveTo(cx, cy - 8); g.lineTo(cx + 6, cy + 6); g.lineTo(cx, cy + 3); g.lineTo(cx - 6, cy + 6); g.closePath(); g.fill();
    // etiketler
    g.fillStyle = INK3; g.font = `600 10px ${FONT}`; g.textAlign = 'center';
    g.fillText('ÖN', cx, 7); g.fillText('ARKA', cx, h - 6);
    g.textAlign = 'left'; g.fillText('SOL', 0, cy);
    g.textAlign = 'right'; g.fillText('SAĞ', w, cy);
  }
}

// ───────────────────────────── YAPAY UFUK
export class Horizon {
  constructor(canvas) { this.c = canvas; this.roll = 0; this.pitch = 0; }
  set(r, p) { this.roll = r; this.pitch = p; }
  draw() {
    const [g, w, h] = fit(this.c);
    if (!w) return;
    const cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2 - 1;
    g.clearRect(0, 0, w, h);
    g.save();
    g.beginPath(); g.arc(cx, cy, R, 0, Math.PI * 2); g.clip();
    g.translate(cx, cy); g.rotate(-this.roll * Math.PI / 180);
    const off = this.pitch * 1.6;
    g.fillStyle = '#e3eefc'; g.fillRect(-R * 2, -R * 2, R * 4, R * 2 + off);
    g.fillStyle = '#ececf0'; g.fillRect(-R * 2, off, R * 4, R * 2);
    g.strokeStyle = BLUE; g.lineWidth = 1.5;
    g.beginPath(); g.moveTo(-R, off); g.lineTo(R, off); g.stroke();
    g.restore();
    g.strokeStyle = INK; g.lineWidth = 2; g.lineCap = 'round';
    g.beginPath(); g.moveTo(cx - 17, cy); g.lineTo(cx - 6, cy); g.moveTo(cx + 6, cy); g.lineTo(cx + 17, cy); g.stroke();
    g.fillStyle = INK; g.beginPath(); g.arc(cx, cy, 2, 0, Math.PI * 2); g.fill();
    g.strokeStyle = 'rgba(0,0,0,.08)'; g.lineWidth = 1;
    g.beginPath(); g.arc(cx, cy, R - .5, 0, Math.PI * 2); g.stroke();
  }
}

// ───────────────────────────── ZİHİN HARİTASI
export class MindMap {
  constructor(canvas) { this.c = canvas; this.reset(null); this.truth = false; }
  reset(maze) { this.maze = maze; this.cells = []; this.marks = []; this.hits = []; this.exitFound = false; this.pos = null; this.yaw = 0; }
  setMind(m) { this.cells = m.cells || []; this.marks = m.marks || []; }
  addHits(h) { for (const p of h) this.hits.push(p); }
  setPose(p, yaw) { this.pos = p; this.yaw = yaw; }
  draw() {
    const [g, w, h] = fit(this.c);
    if (!w || !this.maze) return;
    const m = this.maze, n = m.n, C = m.cell, W = n * C;
    const pad = 4, s = (Math.min(w, h) - pad * 2) / W;
    const X = (x) => pad + x * s, Y = (y) => h - pad - y * s;
    g.clearRect(0, 0, w, h);
    // hücreler
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      g.fillStyle = '#f2f2f7';
      g.fillRect(X(i * C) + 1, Y((j + 1) * C) + 1, C * s - 2, C * s - 2);
    }
    let maxV = 1;
    for (const c of this.cells) maxV = Math.max(maxV, c.v);
    for (const c of this.cells) {
      if (!c.v) continue;
      g.fillStyle = `rgba(0,113,227,${0.14 + 0.22 * (c.v / maxV)})`;
      g.fillRect(X(c.c[0] * C) + 1, Y((c.c[1] + 1) * C) + 1, C * s - 2, C * s - 2);
    }
    if (this.truth) {
      g.fillStyle = 'rgba(0,0,0,.14)';
      for (const [cx, cy, hx, hy] of m.boxes) g.fillRect(X(cx - hx), Y(cy + hy), 2 * hx * s, 2 * hy * s);
    }
    // lidar noktaları
    g.fillStyle = 'rgba(0,113,227,.55)';
    for (const [qx, qy] of this.hits) g.fillRect(X(qx / 10) - 0.75, Y(qy / 10) - 0.75, 1.5, 1.5);
    // bilinen duvarlar
    g.strokeStyle = INK; g.lineWidth = 2; g.lineCap = 'round';
    g.beginPath();
    for (const c of this.cells) {
      const [i, j] = c.c;
      for (const [d, open] of Object.entries(c.w)) {
        if (open !== false) continue;
        const x0 = i * C, y0 = j * C;
        if (d === 'G') { g.moveTo(X(x0), Y(y0)); g.lineTo(X(x0 + C), Y(y0)); }
        if (d === 'K') { g.moveTo(X(x0), Y(y0 + C)); g.lineTo(X(x0 + C), Y(y0 + C)); }
        if (d === 'B') { g.moveTo(X(x0), Y(y0)); g.lineTo(X(x0), Y(y0 + C)); }
        if (d === 'D') { g.moveTo(X(x0 + C), Y(y0)); g.lineTo(X(x0 + C), Y(y0 + C)); }
      }
    }
    g.stroke();
    // geçit işaretleri
    for (const [a, b, cnt] of this.marks) {
      let x, y;
      if (typeof b === 'string') { const [dx, dy] = DIRV[b]; x = (a[0] + .5 + dx * .5) * C; y = (a[1] + .5 + dy * .5) * C; }
      else { x = ((a[0] + b[0]) / 2 + .5) * C; y = ((a[1] + b[1]) / 2 + .5) * C; }
      g.fillStyle = cnt >= 2 ? '#ff3b30' : '#ff9f0a';
      g.beginPath(); g.arc(X(x), Y(y), 2.6, 0, Math.PI * 2); g.fill();
    }
    // başlangıç
    const [si, sj] = m.start;
    g.strokeStyle = '#8e8e93'; g.lineWidth = 1.5;
    g.beginPath(); g.arc(X((si + .5) * C), Y((sj + .5) * C), C * s * 0.26, 0, Math.PI * 2); g.stroke();
    // çıkış
    if (this.exitFound || this.truth) {
      const [ei, ej] = m.exitCell, [dx, dy] = DIRV[m.exitDir];
      g.fillStyle = '#34c759';
      g.beginPath(); g.arc(X((ei + .5 + dx * .5) * C), Y((ej + .5 + dy * .5) * C), 4, 0, Math.PI * 2); g.fill();
    }
    // drone
    if (this.pos) {
      g.save(); g.translate(X(this.pos[0]), Y(this.pos[1])); g.rotate(-this.yaw);
      g.fillStyle = 'rgba(0,113,227,.18)'; g.beginPath(); g.arc(0, 0, 9, 0, Math.PI * 2); g.fill();
      g.fillStyle = BLUE; g.strokeStyle = '#fff'; g.lineWidth = 1.5;
      g.beginPath(); g.moveTo(7, 0); g.lineTo(-4.5, 4.5); g.lineTo(-2, 0); g.lineTo(-4.5, -4.5); g.closePath(); g.fill(); g.stroke();
      g.restore();
    }
  }
}
