// Demo oynatıcı: sunucu yokken (GitHub Pages) önceden kaydedilmiş görevleri oynatır.
// Kayıtlar `python -m app.record_demo` ile gerçek fizik ve gerçek qwen3.5:9b çıktısıyla üretilir;
// bu sınıf sunucunun WebSocket'inin yerini alır: aynı mesajları aynı sırayla, kayıttaki
// simülasyon saatine göre gönderir ve arayüzün komutlarını (başlat, duraklat, hız…) karşılar.

const MAX_DT = 0.25;

export class DemoPlayer {
  constructor(emit) {
    this.emit = emit;
    this.index = null;
    this.cache = new Map();
    this.rec = null;
    this.i = 0;
    this.clock = 0;
    this.started = false;
    this.paused = false;
    this.settings = { mode: 'llm', speed: 1, size: 6, seed: null };
    this.last = null;
    this.loadToken = 0;
    requestAnimationFrame((t) => this.frame(t));
  }

  async open() {
    const r = await fetch('demo/index.json', { cache: 'no-cache' });
    if (!r.ok) throw new Error(`demo/index.json yüklenemedi (${r.status})`);
    this.index = await r.json();
    const first = this.index.runs[0];
    await this.load(first.size, first.seed, 'llm');
  }

  get mazes() {
    const seen = new Set(), out = [];
    for (const r of this.index.runs) {
      const k = `${r.size}:${r.seed}`;
      if (!seen.has(k)) { seen.add(k); out.push({ size: r.size, seed: r.seed }); }
    }
    return out;
  }

  find(size, seed, mode) {
    const runs = this.index.runs;
    return runs.find((r) => r.size === size && r.seed === seed && r.mode === mode)
      || runs.find((r) => r.size === size && r.mode === mode)
      || runs.find((r) => r.mode === mode) || runs[0];
  }

  async load(size, seed, mode) {
    const run = this.find(size, seed, mode);
    const token = ++this.loadToken;
    let rec = this.cache.get(run.file);
    if (!rec) {
      const r = await fetch(`demo/${run.file}`);
      if (!r.ok) throw new Error(`${run.file} yüklenemedi (${r.status})`);
      rec = await r.json();
      this.cache.set(run.file, rec);
    }
    if (token !== this.loadToken) return;      // bu arada başka bir kayıt istendi
    this.rec = rec;
    this.i = 0;
    this.clock = 0;
    this.started = false;
    this.paused = false;
    Object.assign(this.settings, { mode: rec.mode, size: rec.size, seed: rec.seed });
    this.emit({
      ...rec.init,
      settings: { ...this.settings },
      paused: false,
      llm: {
        status: 'hazir', model: rec.model, loadSeconds: null, vramGb: null,
        detail: `Kayıttan oynatma: ${rec.model} kararları gerçek bir çalıştırmadan kaydedildi.`,
      },
    });
    this.emitSettings();
  }

  emitSettings() {
    this.emit({ type: 'settings', settings: { ...this.settings }, paused: this.paused });
  }

  command(o) {
    if (!this.rec) return;
    const cur = this.settings;
    switch (o.cmd) {
      case 'start':
        if (!this.started) { this.started = true; this.clock = 0; }
        break;
      case 'pause':
        if (this.started) this.paused = !this.paused;
        this.emitSettings();
        break;
      case 'speed':
        cur.speed = Math.max(0.25, Math.min(8, Number(o.value) || 1));
        this.emitSettings();
        break;
      case 'mode':
        if (o.value !== cur.mode) this.load(cur.size, cur.seed, o.value);
        break;
      case 'reset':
        this.load(cur.size, cur.seed, cur.mode);
        break;
      case 'new': {
        const list = this.mazes;
        let next;
        if (o.size && o.size !== cur.size) {
          next = list.find((m) => m.size === o.size) || list[0];
        } else {
          const k = list.findIndex((m) => m.size === cur.size && m.seed === cur.seed);
          next = list[(k + 1) % list.length];
        }
        this.load(next.size, next.seed, cur.mode);
        break;
      }
    }
  }

  frame(now) {
    requestAnimationFrame((t) => this.frame(t));
    const dt = this.last == null ? 0 : Math.min(MAX_DT, (now - this.last) / 1000);
    this.last = now;
    if (!this.rec || !this.started || this.paused) return;
    this.clock += dt * this.settings.speed;
    const msgs = this.rec.msgs;
    while (this.i < msgs.length) {
      const m = msgs[this.i];
      if (m.type === 'state' && m.t > this.clock) break;
      this.emit(m);
      this.i++;
    }
  }
}
