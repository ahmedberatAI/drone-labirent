// 3D sahne — beyaz mimari maket görünümü.
// Koordinatlar: MuJoCo (x, y, z-yukarı)  →  Three (x, z, -y)
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { Line2 } from 'three/addons/lines/Line2.js';
import { LineGeometry } from 'three/addons/lines/LineGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';

const V = (x, y, z = 0) => new THREE.Vector3(x, z, -y);
const DIRV = { K: [0, 1], D: [1, 0], G: [0, -1], B: [-1, 0] };
const ROTORS = [[1, 1], [-1, 1], [-1, -1], [1, -1]];
const DRONE_SCALE = 1.6;
const BG = 0xd5d8de;
const BLUE = 0x0071e3;
const GREEN = 0x34c759;
const FONT = '"InterVar", "Segoe UI", sans-serif';

function canvasTex(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

const dotTex = canvasTex(64, 64, (g, w) => {
  const r = g.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
  r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(0.55, 'rgba(255,255,255,1)'); r.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = r; g.fillRect(0, 0, w, w);
});

const propTex = canvasTex(256, 256, (g, w) => {
  const c = w / 2;
  g.fillStyle = 'rgba(29,29,31,.10)'; g.beginPath(); g.arc(c, c, c - 1, 0, Math.PI * 2); g.fill();
  g.strokeStyle = 'rgba(29,29,31,.22)'; g.lineWidth = 3; g.beginPath(); g.arc(c, c, c - 3, 0, Math.PI * 2); g.stroke();
  g.fillStyle = 'rgba(29,29,31,.38)';
  for (let k = 0; k < 2; k++) {
    g.save(); g.translate(c, c); g.rotate(k * Math.PI);
    g.beginPath(); g.ellipse(c * .48, 0, c * .48, c * .06, 0, 0, Math.PI * 2); g.fill(); g.restore();
  }
});

const shadowTex = canvasTex(128, 128, (g, w) => {
  const r = g.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
  r.addColorStop(0, 'rgba(0,0,0,.5)'); r.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = r; g.fillRect(0, 0, w, w);
});

function padTex(label, color) {
  return canvasTex(512, 512, (g, w) => {
    const c = w / 2;
    g.fillStyle = '#ffffff'; g.beginPath(); g.arc(c, c, c - 2, 0, Math.PI * 2); g.fill();
    g.strokeStyle = color; g.lineWidth = 10; g.beginPath(); g.arc(c, c, c - 14, 0, Math.PI * 2); g.stroke();
    g.fillStyle = color; g.font = `600 64px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(label, c, c + 2);
  });
}

export class Scene3D {
  constructor(el) {
    this.el = el;
    const R = this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    R.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    R.outputColorSpace = THREE.SRGBColorSpace;
    R.toneMapping = THREE.NeutralToneMapping;
    R.toneMappingExposure = 1.0;
    R.shadowMap.enabled = true;
    R.shadowMap.type = THREE.PCFSoftShadowMap;
    el.appendChild(R.domElement);

    const S = this.scene = new THREE.Scene();
    S.background = new THREE.Color(BG);
    S.fog = new THREE.Fog(BG, 30, 90);
    const pmrem = new THREE.PMREMGenerator(R);
    S.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    S.environmentIntensity = 0.55;

    this.camera = new THREE.PerspectiveCamera(36, 1, 0.05, 400);
    this.controls = new OrbitControls(this.camera, R.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = 1.42;
    this.controls.minDistance = 2;
    this.controls.maxDistance = 70;

    S.add(new THREE.HemisphereLight(0xffffff, 0xb9bdc6, 1.1));
    const sun = this.sun = new THREE.DirectionalLight(0xfffaf3, 2.9);
    sun.castShadow = true;
    sun.shadow.mapSize.set(4096, 4096);
    sun.shadow.bias = -0.0004;
    sun.shadow.normalBias = 0.03;
    S.add(sun, sun.target);

    const ground = new THREE.Mesh(new THREE.PlaneGeometry(600, 600),
      new THREE.MeshStandardMaterial({ color: 0xcfd2d8, roughness: 1, metalness: 0 }));
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.08;
    ground.receiveShadow = true;
    S.add(ground);

    this.mazeGroup = new THREE.Group(); S.add(this.mazeGroup);
    this.markGroup = new THREE.Group(); S.add(this.markGroup);
    this._buildDrone();
    this._buildRays();
    this._buildTrail();

    this.camMode = 'genel';
    this.camAnim = null;
    this.showFog = true;
    this.clock = new THREE.Clock();
    this.cinemaAngle = 0;
    this.motors = [0, 0, 0, 0];
    this.dronePos = new THREE.Vector3();
    this.droneTarget = new THREE.Vector3();
    this.droneQuat = new THREE.Quaternion();
    this.anims = [];

    new ResizeObserver(() => this.resize()).observe(el);
    this.resize();
    R.setAnimationLoop(() => this.tick());
  }

  resize() {
    const w = this.el.clientWidth, h = this.el.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.trailMat.resolution.set(w, h);
  }

  // ───────────────────────────── labirent
  buildMaze(m) {
    this.maze = m;
    const G = this.mazeGroup;
    G.traverse(o => { if (o.geometry) o.geometry.dispose(); });
    G.clear();
    this.markGroup.clear();
    const C = m.cell, n = m.n, W = n * C, H = m.wallH;
    this.center = V(W / 2, W / 2);
    this.scene.fog.near = W * 2.2; this.scene.fog.far = W * 6;

    // maket kaidesi
    const plinth = new THREE.Mesh(new RoundedBoxGeometry(W + 1.0, 0.08, W + 1.0, 3, 0.03),
      new THREE.MeshStandardMaterial({ color: 0xf5f6f8, roughness: 0.95 }));
    plinth.position.copy(V(W / 2, W / 2, -0.04));
    plinth.receiveShadow = true; plinth.castShadow = true;
    G.add(plinth);

    // hücre ızgarası (çok ince)
    const gp = [];
    for (let k = 0; k <= n; k++) {
      gp.push(V(k * C, 0, 0.002), V(k * C, W, 0.002), V(0, k * C, 0.002), V(W, k * C, 0.002));
    }
    const grid = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(gp),
      new THREE.LineBasicMaterial({ color: 0xe1e3e8 }));
    G.add(grid);

    // ziyaret karoları
    this.tiles = {};
    const tileGeo = new THREE.PlaneGeometry(C * 0.96, C * 0.96);
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      const t = new THREE.Mesh(tileGeo, new THREE.MeshStandardMaterial({ color: 0xc4dbf8, roughness: 1, transparent: true, opacity: 0 }));
      t.rotation.x = -Math.PI / 2;
      t.position.copy(V((i + 0.5) * C, (j + 0.5) * C, 0.003));
      t.receiveShadow = true;
      G.add(t);
      this.tiles[i + ',' + j] = t;
    }

    // duvarlar
    this.wallSolid = new THREE.MeshStandardMaterial({ color: 0x3e3e44, roughness: 0.55, metalness: 0.05 });
    this.walls = [];
    for (const [cx, cy, hx, hy] of m.boxes) {
      const geo = new RoundedBoxGeometry(2 * hx, H, 2 * hy, 2, 0.02);
      const mat = this.wallSolid.clone();
      mat.transparent = true; mat.opacity = this.showFog ? 0.1 : 1; mat.depthWrite = !this.showFog;
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.copy(V(cx, cy, H / 2));
      mesh.castShadow = !this.showFog; mesh.receiveShadow = true;
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(2 * hx, H, 2 * hy)),
        new THREE.LineBasicMaterial({ color: 0x8e8e93, transparent: true, opacity: this.showFog ? 0.55 : 0.0 }));
      edges.position.copy(mesh.position);
      G.add(mesh, edges);
      this.walls.push({ mesh, edges, seen: false, b: [cx - hx - 0.15, cx + hx + 0.15, cy - hy - 0.15, cy + hy + 0.15] });
    }

    // başlangıç
    const [si, sj] = m.start;
    const sp = new THREE.Mesh(new THREE.CircleGeometry(0.7, 64),
      new THREE.MeshStandardMaterial({ map: padTex('BAŞLANGIÇ', '#8e8e93'), roughness: 1 }));
    sp.rotation.x = -Math.PI / 2; sp.position.copy(V((si + 0.5) * C, (sj + 0.5) * C, 0.006));
    sp.receiveShadow = true;
    G.add(sp);

    // çıkış kapısı + iniş pisti
    const [ei, ej] = m.exitCell, [dx, dy] = DIRV[m.exitDir];
    const gx = (ei + 0.5) * C + dx * C / 2, gy = (ej + 0.5) * C + dy * C / 2;
    const gateMat = new THREE.MeshStandardMaterial({ color: GREEN, roughness: 0.5 });
    const along = dx !== 0 ? [0, 1] : [1, 0];
    for (const s of [-1, 1]) {
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, H + 0.3, 16), gateMat);
      post.position.copy(V(gx + along[0] * s * (C / 2 - 0.1), gy + along[1] * s * (C / 2 - 0.1), (H + 0.3) / 2));
      post.castShadow = true;
      G.add(post);
    }
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, C - 0.2, 16), gateMat);
    beam.rotation.set(along[1] ? Math.PI / 2 : 0, 0, along[0] ? Math.PI / 2 : 0);
    beam.position.copy(V(gx, gy, H + 0.3));
    beam.castShadow = true;
    G.add(beam);

    const [px, py] = m.pad;
    const padBase = new THREE.Mesh(new THREE.CylinderGeometry(0.9, 0.9, 0.08, 64), new THREE.MeshStandardMaterial({ color: 0xf5f6f8, roughness: 0.9 }));
    padBase.position.copy(V(px, py, -0.04)); padBase.receiveShadow = true; padBase.castShadow = true;
    G.add(padBase);
    const pad = new THREE.Mesh(new THREE.CircleGeometry(0.8, 64),
      new THREE.MeshStandardMaterial({ map: padTex('ÇIKIŞ', '#28a745'), roughness: 1 }));
    pad.rotation.x = -Math.PI / 2; pad.position.copy(V(px, py, 0.004)); pad.receiveShadow = true;
    G.add(pad);
    this.exitRing = new THREE.Mesh(new THREE.RingGeometry(0.8, 0.84, 96),
      new THREE.MeshBasicMaterial({ color: GREEN, transparent: true, opacity: 0.6, depthWrite: false }));
    this.exitRing.rotation.x = -Math.PI / 2; this.exitRing.position.copy(V(px, py, 0.008));
    G.add(this.exitRing);

    // gölge kamerası
    const sh = this.sun.shadow.camera;
    const ext = W * 0.8 + 3;
    sh.left = -ext; sh.right = ext; sh.top = ext; sh.bottom = -ext; sh.near = 1; sh.far = W * 4 + 40;
    sh.updateProjectionMatrix();
    this.sun.position.copy(this.center).add(new THREE.Vector3(-W * 0.75, W * 1.05 + 5, W * 0.85));
    this.sun.target.position.copy(this.center);

    this.resetTrail();
    this.setCamera(this.camMode, true);
  }

  markSeen(hits) {
    if (!this.walls) return;
    for (const [qx, qy] of hits) {
      const x = qx / 10, y = qy / 10;
      for (const w of this.walls) {
        if (w.seen) continue;
        if (x >= w.b[0] && x <= w.b[1] && y >= w.b[2] && y <= w.b[3]) {
          w.seen = true;
          if (this.showFog) this._reveal(w);
        }
      }
    }
  }

  _reveal(w) {
    w.mesh.castShadow = true;
    this.anims.push({ t: 0, d: 0.6, f: (k) => {
      w.mesh.material.opacity = 0.1 + 0.9 * k;
      w.edges.material.opacity = 0.55 * (1 - k);
      if (k >= 1) { w.mesh.material.transparent = false; w.mesh.material.depthWrite = true; w.mesh.material.needsUpdate = true; }
    } });
  }

  setFog(on) {
    this.showFog = on;
    for (const w of this.walls || []) {
      const solid = !on || w.seen;
      w.mesh.material.transparent = !solid; w.mesh.material.depthWrite = solid;
      w.mesh.material.opacity = solid ? 1 : 0.1;
      w.mesh.material.needsUpdate = true;
      w.mesh.castShadow = solid;
      w.edges.material.opacity = solid ? 0 : 0.55;
    }
  }

  setRays(on) { this.rays.visible = on; this.hitPts.visible = on; }

  setVisits(cells) {
    if (!this.tiles) return;
    for (const c of cells) {
      const t = this.tiles[c.c[0] + ',' + c.c[1]];
      if (!t) continue;
      const v = c.v || 0;
      t.material.opacity = v > 0 ? Math.min(0.7 + 0.12 * (v - 1), 1) : 0;
    }
  }

  // ───────────────────────────── drone
  _buildDrone() {
    const g = this.drone = new THREE.Group();
    const inner = new THREE.Group();
    inner.scale.setScalar(DRONE_SCALE);
    g.add(inner);
    const graphite = new THREE.MeshPhysicalMaterial({ color: 0x3a3a3c, roughness: 0.38, metalness: 0.45, clearcoat: 0.6, clearcoatRoughness: 0.3 });
    const shellM = new THREE.MeshPhysicalMaterial({ color: 0xf5f5f7, roughness: 0.22, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.12 });
    const dark = new THREE.MeshStandardMaterial({ color: 0x1d1d1f, roughness: 0.3, metalness: 0.7 });
    const blueM = new THREE.MeshStandardMaterial({ color: BLUE, emissive: BLUE, emissiveIntensity: 0.6, roughness: 0.4 });

    const body = new THREE.Mesh(new RoundedBoxGeometry(0.17, 0.05, 0.12, 4, 0.022), graphite);
    body.castShadow = true;
    inner.add(body);
    const shell = new THREE.Mesh(new THREE.SphereGeometry(0.07, 48, 24, 0, Math.PI * 2, 0, Math.PI / 2), shellM);
    shell.scale.set(1.25, 0.55, 0.92); shell.position.y = 0.022; shell.castShadow = true;
    inner.add(shell);
    const lid = new THREE.Mesh(new THREE.CylinderGeometry(0.024, 0.027, 0.03, 32), dark);
    lid.position.y = 0.066; lid.castShadow = true; inner.add(lid);
    const lidRing = new THREE.Mesh(new THREE.TorusGeometry(0.0255, 0.0025, 8, 40), blueM);
    lidRing.rotation.x = Math.PI / 2; lidRing.position.y = 0.07; inner.add(lidRing);
    const eye = new THREE.Mesh(new THREE.BoxGeometry(0.008, 0.008, 0.016), blueM);
    eye.position.set(0.025, 0.068, 0);
    this.lidHead = new THREE.Group(); this.lidHead.add(eye); inner.add(this.lidHead);

    this.props = [];
    const r = 0.2 / Math.SQRT2;
    ROTORS.forEach(([sx, sy], k) => {
      const x = sx * r, z = -sy * r;
      const len = Math.hypot(x, z);
      const arm = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.011, len, 12), graphite);
      arm.rotation.z = Math.PI / 2; arm.position.x = len / 2; arm.castShadow = true;
      const armG = new THREE.Group(); armG.add(arm);
      armG.rotation.y = Math.atan2(-z, x);
      inner.add(armG);
      const motor = new THREE.Mesh(new THREE.CylinderGeometry(0.019, 0.022, 0.03, 28), dark);
      motor.position.set(x, 0.01, z); motor.castShadow = true;
      inner.add(motor);
      const prop = new THREE.Mesh(new THREE.CircleGeometry(0.105, 48),
        new THREE.MeshBasicMaterial({ map: propTex, transparent: true, depthWrite: false, side: THREE.DoubleSide }));
      prop.rotation.x = -Math.PI / 2; prop.position.set(x, 0.03, z);
      inner.add(prop);
      this.props.push({ mesh: prop, dir: k % 2 === 0 ? 1 : -1 });
      const led = new THREE.Mesh(new THREE.SphereGeometry(0.006, 12, 8),
        new THREE.MeshStandardMaterial({ color: sx > 0 ? GREEN : 0xff3b30, emissive: sx > 0 ? GREEN : 0xff3b30, emissiveIntensity: 1.2 }));
      led.position.set(x, -0.006, z);
      inner.add(led);
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.0035, 0.0035, 0.065, 8), graphite);
      leg.position.set(x * 0.55, -0.05, z * 0.55); inner.add(leg);
    });
    this.scene.add(g);

    this.blob = new THREE.Mesh(new THREE.PlaneGeometry(1, 1),
      new THREE.MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false }));
    this.blob.rotation.x = -Math.PI / 2;
    this.scene.add(this.blob);
  }

  // ───────────────────────────── lidar
  _buildRays() {
    const N = 90;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(N * 6), 3));
    this.rays = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: BLUE, transparent: true, opacity: 0.13, depthWrite: false }));
    this.rays.frustumCulled = false;
    const pg = new THREE.BufferGeometry();
    pg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(N * 3), 3));
    this.hitPts = new THREE.Points(pg, new THREE.PointsMaterial({ size: 0.075, color: BLUE, alphaMap: dotTex, transparent: true, depthWrite: false }));
    this.hitPts.frustumCulled = false;
    this.scene.add(this.rays, this.hitPts);
  }

  setLidar(dists, yaw, range) {
    if (!this.lastP) return;
    const p = this.lastP;
    const N = dists.length;
    const pos = this.rays.geometry.attributes.position.array;
    const pp = this.hitPts.geometry.attributes.position.array;
    const oz = p[2] + 0.068 * DRONE_SCALE;
    for (let i = 0; i < N; i++) {
      const a = yaw + i * (2 * Math.PI / N);
      const d = dists[i];
      const x = p[0] + d * Math.cos(a), y = p[1] + d * Math.sin(a);
      pos[i * 6] = p[0]; pos[i * 6 + 1] = oz; pos[i * 6 + 2] = -p[1];
      pos[i * 6 + 3] = x; pos[i * 6 + 4] = oz; pos[i * 6 + 5] = -y;
      const hit = d < range - 0.05;
      pp[i * 3] = hit ? x : 0; pp[i * 3 + 1] = hit ? oz : -50; pp[i * 3 + 2] = hit ? -y : 0;
    }
    this.rays.geometry.attributes.position.needsUpdate = true;
    this.hitPts.geometry.attributes.position.needsUpdate = true;
  }

  // ───────────────────────────── rota (Apple Haritalar tarzı kalın çizgi)
  _buildTrail() {
    this.trailMat = new LineMaterial({ color: BLUE, linewidth: 4, worldUnits: false, transparent: true, opacity: 0.92, depthWrite: false });
    this.trailPts = [];
    this.trail = null;
    this.trailDirty = false;
    this.trailT = 0;
  }

  resetTrail() {
    this.trailPts = [];
    this.lastTrail = null;
    if (this.trail) { this.scene.remove(this.trail); this.trail.geometry.dispose(); this.trail = null; }
  }

  loadTrail(pts) { this.resetTrail(); for (const [x, y] of pts) this._pushTrail(V(x, y, 0.02)); this._rebuildTrail(); }

  _pushTrail(v) {
    if (this.lastTrail && this.lastTrail.distanceTo(v) < 0.05) return;
    this.trailPts.push(v.x, v.y, v.z);
    this.lastTrail = v.clone();
    this.trailDirty = true;
  }

  _rebuildTrail() {
    this.trailDirty = false;
    if (this.trailPts.length < 6) return;
    if (this.trail) { this.scene.remove(this.trail); this.trail.geometry.dispose(); }
    const geo = new LineGeometry();
    geo.setPositions(this.trailPts);
    this.trail = new Line2(geo, this.trailMat);
    this.trail.computeLineDistances();
    this.trail.renderOrder = 2;
    this.scene.add(this.trail);
  }

  // ───────────────────────────── durum
  updateDrone(s) {
    this.lastP = s.p;
    this.droneTarget.copy(V(s.p[0], s.p[1], s.p[2]));
    const [w, x, y, z] = s.q;
    this.droneQuat.set(x, z, -y, w);
    this.motors = s.motors;
    this.armed = s.armed;
    if (!this._init) { this.dronePos.copy(this.droneTarget); this.drone.quaternion.copy(this.droneQuat); this._init = true; }
    if (s.armed && s.p[2] > 0.25) this._pushTrail(V(s.p[0], s.p[1], 0.02));
  }

  snapDrone() { this._init = false; }

  // ───────────────────────────── karar okları
  showOptions(cell, options) {
    this.markGroup.clear();
    if (!this.maze) return;
    const C = this.maze.cell;
    const cx = (cell[0] + 0.5) * C, cy = (cell[1] + 0.5) * C;
    this.optMeshes = {};
    const shape = new THREE.Shape();
    shape.moveTo(0, 0.2); shape.lineTo(0.2, 0); shape.lineTo(0.13, -0.07); shape.lineTo(0, 0.06);
    shape.lineTo(-0.13, -0.07); shape.lineTo(-0.2, 0); shape.closePath();
    const geo = new THREE.ShapeGeometry(shape);
    for (const o of options) {
      if (!o.open) continue;
      const [dx, dy] = DIRV[o.abs];
      const color = o.exit ? GREEN : (o.valid ? 0x8e8e93 : 0xd1d1d6);
      const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: o.valid ? 0.75 : 0.5, depthWrite: false, side: THREE.DoubleSide });
      const m = new THREE.Mesh(geo, mat);
      m.rotation.x = -Math.PI / 2;
      m.rotation.z = Math.atan2(dy, dx) - Math.PI / 2;
      m.position.copy(V(cx + dx * C * 0.32, cy + dy * C * 0.32, 0.012));
      m.renderOrder = 3;
      this.markGroup.add(m);
      this.optMeshes[o.rel] = m;
    }
  }

  chooseOption(rel) {
    for (const [k, m] of Object.entries(this.optMeshes || {})) {
      if (k === rel) {
        m.material.color.setHex(BLUE); m.material.opacity = 1;
        this.anims.push({ t: 0, d: 0.35, f: (e) => m.scale.setScalar(1 + 0.3 * e) });
      } else {
        m.material.opacity = 0.18;
      }
    }
  }

  clearOptions() {
    for (const m of [...this.markGroup.children]) {
      const start = m.material.opacity;
      this.anims.push({ t: 0, d: 0.4, f: (k) => { m.material.opacity = start * (1 - k); if (k >= 1) this.markGroup.remove(m); } });
    }
  }

  // ───────────────────────────── kamera
  setCamera(mode, instant = false) {
    this.camMode = mode;
    if (!this.maze) return;
    const W = this.maze.n * this.maze.cell;
    const c = this.center.clone();
    let pos = null, target = c.clone();
    if (mode === 'genel') { pos = c.clone().add(new THREE.Vector3(-W * 0.06, W * 1.32, W * 1.24)); target = c.clone().add(new THREE.Vector3(0, -0.2, W * 0.04)); }
    else if (mode === 'ustten') { pos = c.clone().add(new THREE.Vector3(0, W * 2.05, 0.01)); }
    this.controls.enabled = (mode === 'genel' || mode === 'ustten');
    if (pos) {
      if (instant) { this.camera.position.copy(pos); this.controls.target.copy(target); }
      else this.camAnim = { from: this.camera.position.clone(), to: pos, tf: this.controls.target.clone(), tt: target, t: 0 };
    }
  }

  screenPos(offsetY = 0.45) {
    const v = this.dronePos.clone(); v.y += offsetY;
    v.project(this.camera);
    if (v.z > 1) return null;
    return { x: (v.x + 1) / 2 * this.el.clientWidth, y: (1 - v.y) / 2 * this.el.clientHeight };
  }

  // ───────────────────────────── döngü
  tick() {
    const dt = Math.min(this.clock.getDelta(), 0.05);
    const t = this.clock.elapsedTime;
    this.dronePos.lerp(this.droneTarget, 0.5);
    this.drone.position.copy(this.dronePos);
    this.drone.quaternion.slerp(this.droneQuat, 0.5);
    this.props.forEach((p, k) => {
      const f = this.motors[k] || 0;
      p.mesh.rotation.z += p.dir * (this.armed ? 20 + Math.sqrt(f) * 26 : 0) * dt;
    });
    this.lidHead.rotation.y += dt * (this.armed ? 8 : 1.2);

    const alt = Math.max(0, this.dronePos.y);
    this.blob.position.set(this.dronePos.x, 0.005, this.dronePos.z);
    const s = 0.7 + alt * 0.3;
    this.blob.scale.set(s, s, 1);
    this.blob.material.opacity = Math.max(0.12, 0.5 - alt * 0.3);

    if (this.exitRing) {
      const k = (t * 0.45) % 1;
      this.exitRing.scale.setScalar(1 + k * 0.5);
      this.exitRing.material.opacity = 0.6 * (1 - k);
    }

    this.anims = this.anims.filter(a => {
      a.t += dt;
      const k = Math.min(1, a.t / a.d);
      a.f(1 - Math.pow(1 - k, 3));
      return k < 1;
    });

    this.trailT += dt;
    if (this.trailDirty && this.trailT > 0.12) { this.trailT = 0; this._rebuildTrail(); }

    if (this.camAnim) {
      const a = this.camAnim; a.t = Math.min(1, a.t + dt / 1.1);
      const e = a.t < 0.5 ? 4 * a.t ** 3 : 1 - (-2 * a.t + 2) ** 3 / 2;
      this.camera.position.lerpVectors(a.from, a.to, e);
      this.controls.target.lerpVectors(a.tf, a.tt, e);
      if (a.t >= 1) this.camAnim = null;
    }
    if (this.camMode === 'takip') {
      const fwd = new THREE.Vector3(1, 0, 0).applyQuaternion(this.drone.quaternion); fwd.y = 0; fwd.normalize();
      const want = this.dronePos.clone().addScaledVector(fwd, -2.8).add(new THREE.Vector3(0, 1.35, 0));
      this.camera.position.lerp(want, 1 - Math.exp(-dt * 2.5));
      const look = this.dronePos.clone().addScaledVector(fwd, 2.2).add(new THREE.Vector3(0, -0.4, 0));
      this.controls.target.lerp(look, 1 - Math.exp(-dt * 5));
      this.camera.lookAt(this.controls.target);
    } else if (this.camMode === 'sinema') {
      this.cinemaAngle += dt * 0.2;
      const want = this.dronePos.clone().add(new THREE.Vector3(Math.cos(this.cinemaAngle) * 4.4, 2.5, Math.sin(this.cinemaAngle) * 4.4));
      this.camera.position.lerp(want, 1 - Math.exp(-dt * 2));
      this.controls.target.lerp(this.dronePos, 1 - Math.exp(-dt * 4));
      this.camera.lookAt(this.controls.target);
    } else {
      this.controls.update();
    }
    this.renderer.render(this.scene, this.camera);
    if (this.onFrame) this.onFrame();
  }
}
