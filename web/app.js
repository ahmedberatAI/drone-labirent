import { Scene3D } from './scene.js';
import { Radar, Horizon, MindMap } from './canvases.js';

const $ = (id) => document.getElementById(id);
const nf = (v, d = 1) => { let x = Number(v); if (Math.abs(x) < 0.5 * 10 ** -d) x = 0; return x.toLocaleString('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d }); };

const REL_NAME = { ILERI: 'İleri', SAG: 'Sağ', SOL: 'Sol', GERI: 'Geri' };
const REL_ROT = { ILERI: 0, SAG: 90, GERI: 180, SOL: -90 };
const MODE_LABEL = { llm: 'LLM', klasik: 'Klasik', otomatik: 'Otomatik', planlayici: 'Planlayıcı', yedek: 'Yedek' };
const PHASE_SHORT = {
  hazir: 'Hazır', kalkis: 'Kalkış', algila: 'Algılıyor', dusun: 'Düşünüyor', don: 'Dönüyor',
  ilerle: 'İlerliyor', geri_izle: 'Geri dönüyor', cikis: 'Çıkıştan geçiyor', inis: 'İniş yapıyor', tamam: 'Tamamlandı',
};
const DIR_NAME = { K: 'Kuzey', D: 'Doğu', G: 'Güney', B: 'Batı' };
const PHASE_STEP = { algila: 0, dusun: 1, don: 2, ilerle: 3, geri_izle: 3 };

const scene = new Scene3D($('three'));
const horizon = new Horizon($('horizon'));
const mind = new MindMap($('mindmap'));
let radar = null;

let ws = null, maze = null, phase = 'hazir', settings = {}, lastState = null, historyCount = 0;
let modelName = 'qwen3.5:9b';

// ───────────────────────────── bağlantı
// Sunucu yoksa (GitHub Pages) ya da adreste ?demo varsa kayıttan oynatma moduna geçilir.
const DEMO = location.hostname.endsWith('github.io') || new URLSearchParams(location.search).has('demo');
let demo = null;

function connect() {
  if (DEMO) return connectDemo();
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = () => setConn(true);
  ws.onclose = () => { setConn(false); setTimeout(connect, 1200); };
  ws.onmessage = (ev) => handle(JSON.parse(ev.data));
}
async function connectDemo() {
  document.body.classList.add('demo');
  $('conn-led').className = 'led ok';
  $('conn-text').textContent = 'Demo kaydı';
  $('conn-item').title = 'Bu sayfa statik bir demo: uçuşlar ve model kararları gerçek bir çalıştırmadan kaydedildi.';
  const { DemoPlayer } = await import('./demo.js');
  demo = new DemoPlayer(handle);
  try { await demo.open(); }
  catch (e) { toast(`Demo kayıtları yüklenemedi: ${e.message}`, 'error'); }
}
function send(o) {
  if (demo) return demo.command(o);
  if (ws && ws.readyState === 1) ws.send(JSON.stringify(o));
}
function setConn(ok) {
  $('conn-led').className = 'led ' + (ok ? 'ok' : 'err');
  $('conn-text').textContent = ok ? 'Bağlı' : 'Bağlantı yok';
}

function handle(m) {
  switch (m.type) {
    case 'init': onInit(m); break;
    case 'state': onState(m); break;
    case 'phase': onPhase(m.phase); break;
    case 'scan': onScan(m); break;
    case 'mind': mind.setMind(m); scene.setVisits(m.cells); break;
    case 'think_start': onThinkStart(m); break;
    case 'think_token': onToken(m.text); break;
    case 'decision': onDecision(m); break;
    case 'move': scene.clearOptions(); break;
    case 'exit_found': mind.exitFound = true; scene.clearOptions(); toast('Çıkış bulundu', 'success'); break;
    case 'done': onDone(m.stats); break;
    case 'log': if (m.level === 'warn' || m.level === 'error') toast(m.text, m.level); break;
    case 'llm': onLLM(m); break;
    case 'settings': applySettings(m.settings, m.paused); break;
  }
}

// ───────────────────────────── başlangıç
function onInit(m) {
  maze = m.maze;
  scene.buildMaze(maze);
  scene.snapDrone();
  scene.loadTrail(m.trail || []);
  if (!radar) radar = new Radar($('radar'), m.lidarRange);
  radar.setOpen(null);
  mind.reset(maze);
  mind.exitFound = !!m.exitFound;
  mind.setMind(m.mind);
  mind.addHits(m.hits);
  scene.markSeen(m.hits);
  scene.setVisits(m.mind.cells);
  $('system').textContent = m.system;
  $('seed').textContent = maze.seed;
  $('shortest').textContent = `${maze.shortest} hücre`;
  $('s-cells').textContent = ` / ${maze.n * maze.n}`;
  onLLM(m.llm);
  applySettings(m.settings, m.paused);
  $('hist').innerHTML = '';
  historyCount = 0;
  $('hist-count').textContent = '';
  if (!m.history.length) $('hist').innerHTML = '<div class="hist-empty">Henüz karar verilmedi.</div>';
  for (const d of m.history) addHistory(d);
  resetDecision();
  onPhase(m.phase);
  updateStats(m.stats);
  $('done').classList.remove('show');
}

function resetDecision() {
  $('dec-step').textContent = 'Henüz karar yok';
  $('dec-sub').textContent = 'Drone bırakıldığında her hücredeki karar burada görünür.';
  setChip('bekliyor');
  $('dec-lat').textContent = '';
  $('dec-action').textContent = '—';
  $('dec-abs').textContent = '';
  $('dec-action-wrap').classList.remove('has');
  const t = $('thought');
  t.className = 'thought placeholder';
  t.textContent = 'Model her kavşakta önce kısa bir gerekçe yazar, ardından yönü seçer.';
  $('raw').textContent = '';
  $('prompt').textContent = '';
  for (const el of document.querySelectorAll('.opt')) {
    el.className = 'opt';
    el.querySelector('.o-info').textContent = '';
    el.querySelector('.o-state').textContent = '';
  }
  hideBubble();
}

// ───────────────────────────── canlı durum
function onState(s) {
  lastState = s;
  scene.updateDrone(s);
  $('sim-clock').textContent = `${nf(s.t, 1)} s`;
  $('t-alt').textContent = nf(s.p[2], 2);
  $('t-spd').textContent = nf(Math.hypot(s.v[0], s.v[1], s.v[2]), 2);
  let yaw = (90 - s.rpy[2]) % 360; if (yaw < 0) yaw += 360;
  $('t-yaw').textContent = Math.round(yaw) % 360;
  if (maze) $('t-cell').textContent = `${Math.floor(s.p[0] / maze.cell)}, ${Math.floor(s.p[1] / maze.cell)}`;
  $('t-roll').textContent = `${nf(s.rpy[0], 1)}°`;
  $('t-pitch').textContent = `${nf(s.rpy[1], 1)}°`;
  horizon.set(s.rpy[0], s.rpy[1]);
  const bars = document.querySelectorAll('#motor-bars .mtr');
  s.motors.forEach((f, i) => {
    bars[i].querySelector('.mtr-fill').style.height = `${(100 * f / 8).toFixed(1)}%`;
    bars[i].title = `M${i + 1}: ${nf(f, 2)} N`;
  });
  if (s.lidar) {
    radar && radar.set(s.lidar);
    scene.setLidar(s.lidar, s.yaw, 8);
    mind.setPose(s.p, s.yaw);
  }
  if (s.hits) { mind.addHits(s.hits); scene.markSeen(s.hits); }
  if (s.stats) updateStats(s.stats);
  else $('s-time').textContent = nf(s.elapsed, 1);
}

function updateStats(st) {
  if (!st) return;
  $('s-time').textContent = nf(st.time, 1);
  $('s-steps').textContent = st.steps;
  $('s-llm').textContent = st.llm;
  $('s-lat').textContent = st.avgLatency != null ? nf(st.avgLatency, 2) : '—';
  $('s-visited').textContent = st.visited;
  $('s-dist').textContent = nf(st.distance, 1);
  $('s-coll').textContent = st.collisions;
  $('s-fb').textContent = st.fallback;
}

// ───────────────────────────── aşamalar
function onPhase(p) {
  phase = p;
  $('phase-text').textContent = PHASE_SHORT[p] || p;
  $('phase-pill').className = 'nav-status' + (p === 'tamam' ? ' done' : p !== 'hazir' ? ' active' : '');
  const idx = PHASE_STEP[p];
  const steps = $('steps');
  steps.classList.toggle('thinking', p === 'dusun');
  const thumb = $('steps-thumb');
  if (idx === undefined) { thumb.style.opacity = 0; }
  else { thumb.style.opacity = 1; thumb.style.transform = `translateX(${idx * 76}px)`; }
  steps.querySelectorAll('span').forEach((el, k) => el.classList.toggle('on', k === idx));
  const ready = p === 'hazir';
  $('btn-start').disabled = !ready;
  $('start-label').textContent = ready ? "Drone'u Bırak" : p === 'tamam' ? 'Tamamlandı' : 'Görevde';
  $('hero').classList.toggle('hidden', !ready);
  if (p === 'ilerle' || p === 'geri_izle') setTimeout(() => { if (phase === 'ilerle' || phase === 'geri_izle') hideBubble(); }, 1500);
}

function onScan(m) {
  if (!radar || !lastState) return;
  const cw = ['K', 'D', 'G', 'B'];
  const heading = cw[((Math.round((90 - lastState.rpy[2]) / 90) % 4) + 4) % 4];
  const rels = ['ILERI', 'SAG', 'GERI', 'SOL'];
  const out = {};
  for (const d of cw) out[rels[(cw.indexOf(d) - cw.indexOf(heading) + 4) % 4]] = m.open[d];
  radar.setOpen(out);
}

// ───────────────────────────── karar
function setChip(mode, thinking = false) {
  const el = $('dec-mode');
  el.className = 'chip ' + mode + (thinking ? ' thinking' : '');
  el.textContent = MODE_LABEL[mode] || 'Bekliyor';
}

function onThinkStart(m) {
  const llm = m.mode === 'llm';
  $('dec-step').textContent = `Adım ${m.step}`;
  $('dec-sub').textContent = `Hücre (${m.cell[0]}, ${m.cell[1]}) · ${DIR_NAME[m.heading]} yönüne bakıyor`;
  setChip(m.mode, llm);
  $('dec-lat').textContent = llm ? 'düşünüyor' : '';
  $('dec-action').textContent = llm ? 'Düşünüyor' : '—';
  $('dec-abs').textContent = '';
  $('dec-action-wrap').classList.remove('has');
  $('prompt').textContent = m.prompt;
  $('raw').textContent = '';
  const t = $('thought');
  t.className = 'thought';
  if (llm) t.innerHTML = '<span class="caret"></span>';
  for (const o of m.options) {
    const el = document.querySelector(`.opt[data-rel="${o.rel}"]`);
    let cls = 'opt', info, state;
    if (!o.open) { cls += ' wall'; info = `${nf(o.dist, 1)} m`; state = 'Duvar'; }
    else if (o.exit) { cls += ' exit'; info = o.absTr; state = 'Çıkış'; }
    else if (!o.valid) { cls += ' closed'; info = `${o.absTr} · 2× geçildi`; state = 'Kapalı'; }
    else if (o.marks) { cls += ' used'; info = `${o.absTr} · ${nf(o.dist, 1)} m · ${o.marks}× geçildi`; state = 'Bilinen'; }
    else { cls += ' new'; info = `${o.absTr} · ${nf(o.dist, 1)} m`; state = 'Yeni yol'; }
    el.className = cls;
    el.querySelector('.o-info').textContent = info;
    el.querySelector('.o-state').textContent = state;
  }
  scene.showOptions(m.cell, m.options);
  if (llm) showBubble(modelName, 'düşünüyor', '<span class="caret"></span>');
}

function extractThought(text) {
  const m = text.match(/"dusunce"\s*:\s*"((?:[^"\\]|\\.)*)/);
  return m ? m[1].replace(/\\n/g, ' ').replace(/\\"/g, '"') : '';
}

function onToken(text) {
  $('raw').textContent = text;
  const t = esc(extractThought(text)) + '<span class="caret"></span>';
  $('thought').innerHTML = t;
  showBubble(modelName, 'düşünüyor', t);
}

function onDecision(d) {
  setChip(d.mode);
  const lat = (d.mode === 'llm' || d.mode === 'yedek') ? `${nf(d.latency, 2)} s` : '';
  $('dec-lat').textContent = d.tokens ? `${lat} · ${d.tokens} token` : lat;
  if (d.raw) $('raw').textContent = pretty(d.raw);
  const t = $('thought');
  t.className = 'thought';
  t.textContent = d.thought;
  $('dec-action').textContent = REL_NAME[d.action];
  $('dec-abs').textContent = d.absTr;
  $('dec-glyph').style.transform = `rotate(${REL_ROT[d.action]}deg)`;
  $('dec-action-wrap').classList.add('has');
  document.querySelectorAll('.opt').forEach((el) => el.classList.toggle('chosen', el.dataset.rel === d.action));
  scene.chooseOption(d.action);
  const who = d.mode === 'llm' ? modelName : d.mode === 'klasik' ? 'Klasik algoritma' : MODE_LABEL[d.mode];
  showBubble(who, lat, `<b>${REL_NAME[d.action]}</b> · ${esc(d.thought)}`);
  addHistory(d);
}

function addHistory(d) {
  const box = $('hist');
  if (historyCount === 0) box.innerHTML = '';
  historyCount++;
  const el = document.createElement('div');
  el.className = 'h-item' + (d.exit ? ' exit' : '');
  const lat = d.mode === 'llm' ? `${nf(d.latency, 2)} s` : '';
  el.innerHTML = `<span class="h-n">${d.step}</span>
    <div class="h-main"><div class="h-title">${REL_NAME[d.action]}<span class="h-abs">${d.absTr}</span></div>
    <div class="h-text">${esc(d.thought)}</div></div>
    <div class="h-side"><span class="h-mode ${d.mode}">${MODE_LABEL[d.mode]}</span><span class="h-lat">${lat}</span></div>`;
  box.prepend(el);
  $('hist-count').textContent = `${historyCount} karar`;
}

// ───────────────────────────── baloncuk
function showBubble(who, meta, html) {
  $('bubble-mode').textContent = who;
  $('bubble-meta').textContent = meta || '';
  $('bubble-text').innerHTML = html;
  $('bubble').classList.add('show');
}
function hideBubble() { $('bubble').classList.remove('show'); }

scene.onFrame = () => {
  const b = $('bubble');
  if (b.classList.contains('show')) {
    const p = scene.screenPos(0.5);
    if (p) { b.style.left = `${p.x}px`; b.style.top = `${p.y}px`; }
  }
  radar && radar.draw();
  horizon.draw();
  mind.draw();
};

// ───────────────────────────── LLM durumu
let llmToastShown = false;
function onLLM(s) {
  modelName = s.model || modelName;
  $('llm-led').className = 'led ' + ({ hazir: 'ok', hata: 'err' }[s.status] || 'wait');
  const txt = { hazir: s.model, yukleniyor: `${s.model} yükleniyor`, baslatiliyor: 'başlatılıyor', hata: 'çevrimdışı' }[s.status] || s.model;
  $('llm-text').textContent = txt;
  $('llm-text').parentElement.title = s.detail || '';
  if (s.status === 'hata') toast(`${s.detail} Klasik algoritma kullanılacak.`, 'warn');
  if (s.status === 'hazir' && s.loadSeconds != null && !llmToastShown) {
    llmToastShown = true;
    toast(`${s.model} hazır · ${nf(s.loadSeconds, 1)} s'de yüklendi`, 'success');
  }
}

// ───────────────────────────── kontroller
function applySettings(st, paused) {
  settings = st;
  segSet('seg-mode', st.mode);
  segSet('seg-size', String(st.size));
  segSet('seg-speed', String(st.speed));
  $('pause-label').textContent = paused ? 'Devam' : 'Duraklat';
}
function segSet(id, v) { document.querySelectorAll(`#${id} button`).forEach((b) => b.classList.toggle('on', b.dataset.v === v)); }
function segBind(id, fn) { document.querySelectorAll(`#${id} button`).forEach((b) => b.addEventListener('click', () => fn(b.dataset.v))); }
segBind('seg-mode', (v) => send({ cmd: 'mode', value: v }));
segBind('seg-speed', (v) => send({ cmd: 'speed', value: Number(v) }));
segBind('seg-size', (v) => send({ cmd: 'new', size: Number(v) }));

const start = () => send({ cmd: 'start' });
$('btn-start').onclick = start;
$('hero-start').onclick = start;
$('btn-new').onclick = () => send({ cmd: 'new' });
$('btn-reset').onclick = () => send({ cmd: 'reset' });
$('btn-pause').onclick = () => send({ cmd: 'pause' });
const openHelp = () => $('help').classList.add('show');
$('btn-help').onclick = openHelp;
$('hero-help').onclick = openHelp;
$('help-close').onclick = () => $('help').classList.remove('show');
$('help').onclick = (e) => { if (e.target.id === 'help') $('help').classList.remove('show'); };
$('done-again').onclick = () => send({ cmd: 'reset' });
$('done-new').onclick = () => send({ cmd: 'new' });
$('done').onclick = (e) => { if (e.target.id === 'done') $('done').classList.remove('show'); };
$('tg-truth').onchange = (e) => { mind.truth = e.target.checked; };
$('tg-fog').onchange = (e) => scene.setFog(e.target.checked);
$('tg-rays').onchange = (e) => scene.setRays(e.target.checked);

document.querySelectorAll('#seg-cam button').forEach((b) => b.addEventListener('click', () => setCam(b.dataset.cam)));
function setCam(c) {
  document.querySelectorAll('#seg-cam button').forEach((x) => x.classList.toggle('on', x.dataset.cam === c));
  scene.setCamera(c);
}

window.addEventListener('keydown', (e) => {
  if (e.target.tagName === 'INPUT') return;
  if (e.code === 'Space') { e.preventDefault(); phase === 'hazir' ? start() : send({ cmd: 'pause' }); }
  else if (e.key === 'n' || e.key === 'N') send({ cmd: 'new' });
  else if (e.key === 'r' || e.key === 'R') send({ cmd: 'reset' });
  else if (e.key === 'p' || e.key === 'P') send({ cmd: 'pause' });
  else if (e.key === 'h' || e.key === 'H') $('help').classList.toggle('show');
  else if (e.key === 'Escape') { $('help').classList.remove('show'); $('done').classList.remove('show'); }
  else if (['1', '2', '3', '4'].includes(e.key)) setCam(['genel', 'takip', 'ustten', 'sinema'][+e.key - 1]);
});

// ───────────────────────────── bitiş
function onDone(st) {
  updateStats(st);
  hideBubble();
  const eff = st.shortest ? Math.round(100 * st.shortest / Math.max(st.steps, 1)) : null;
  $('done-lead').textContent = `Drone labirenti haritasız olarak ${nf(st.time, 1)} saniyede ve ${st.steps} kararla çözdü.` +
    (st.llm ? ` Kararların ${st.llm} tanesini ${modelName} verdi.` : '');
  const cells = [
    ['Süre', `${nf(st.time, 1)} s`],
    ['Karar', st.steps],
    ['En kısa yol', `${st.shortest} hücre`],
    ['LLM kararı', st.llm],
    ['Ort. LLM süresi', st.avgLatency != null ? `${nf(st.avgLatency, 2)} s` : '—'],
    ['Ziyaret edilen', `${st.visited} / ${st.cells}`],
    ['Mesafe', `${nf(st.distance, 1)} m`],
    ['Çarpışma', st.collisions],
    ['Rota verimi', eff != null ? `%${eff}` : '—'],
  ];
  $('done-grid').innerHTML = cells.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join('');
  setTimeout(() => $('done').classList.add('show'), 900);
}

// ───────────────────────────── yardımcılar
function toast(text, level = 'info') {
  const el = document.createElement('div');
  el.className = `toast ${level}`;
  el.textContent = text;
  $('toasts').appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 400); }, 3800);
}
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
function pretty(t) { try { return JSON.stringify(JSON.parse(t), null, 2); } catch { return t; } }

connect();
