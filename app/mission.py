"""Görev mantığı: algıla -> düşün (LLM) -> dön -> ilerle döngüsü.

Drone labirentin haritasını BİLMEZ. Yalnızca:
  * lidar ile o an gördüklerini,
  * kendi hafızasını (hangi hücrelere gitti, hangi geçitlerden kaç kez geçti)
bilir. Her hücrede bu bilgiler metne çevrilir ve LLM'e sorulur.
"""
from __future__ import annotations

import asyncio
import math
import time
from collections import deque

import numpy as np

from .maze import CLOCKWISE, DIR_NAMES, DIR_YAW, DIRS, OPP, Maze
from .physics import FLIGHT_Z, World

REL_OF = {0: "ILERI", 1: "SAG", 2: "GERI", 3: "SOL"}
REL_TR = {"ILERI": "İLERİ", "SAG": "SAĞ", "GERI": "GERİ", "SOL": "SOL"}
REL_LIDAR = {"ILERI": "ön", "SAG": "sağ", "GERI": "arka", "SOL": "sol"}

PHASES = {
    "hazir": "Hazır — bırakılmayı bekliyor",
    "kalkis": "Kalkış",
    "algila": "Algılıyor (lidar taraması)",
    "dusun": "Düşünüyor",
    "don": "Dönüyor",
    "ilerle": "İlerliyor",
    "geri_izle": "Hafızadaki yoldan geri dönüyor",
    "cikis": "Çıkıştan geçiyor",
    "inis": "İniş yapıyor",
    "tamam": "Görev tamamlandı",
}

SYSTEM_PROMPT = """Sen otonom bir keşif dronunun karar birimisin. Bilinmeyen bir labirentin içindesin ve dış duvardaki ÇIKIŞI bulman gerekiyor.
Labirentin haritası sende YOK. Sadece lidar sensörünün o an ölçtüklerini ve kendi hafızanı biliyorsun.
Her adımda bulunduğun hücreden komşu bir hücreye geçersin. Sana yalnızca fiziksel olarak açık ve geçerli seçenekler verilir.

Strateji kuralları (Trémaux yöntemi):
1. ÇIKIŞ seçeneği varsa kesinlikle onu seç.
2. Hiç geçilmemiş geçitleri, daha önce geçilmiş geçitlere tercih et.
3. Hiç gidilmemiş hücreye açılan geçit en değerli seçenektir.
4. Daha önce ziyaret ettiğin bir hücreye YENİ bir geçitten geldiysen ve geldiğin yol tekrar kullanılabiliyorsa GERI dön (döngüyü kapat).
5. Eşit seçenekler arasında keşfedilmemiş bölgeye doğru ve uzun açık koridorlu yönü seç.

Cevabın JSON olsun: önce "dusunce" alanına TEK CÜMLELİK, en fazla 15 kelimelik Türkçe gerekçe yaz (örnek: "Sağdaki hücre hiç ziyaret edilmedi, oraya gidiyorum."), sonra "eylem" alanında seçimini ver."""


def rel_dir(heading: str, d: str) -> str:
    return REL_OF[(CLOCKWISE.index(d) - CLOCKWISE.index(heading)) % 4]


def abs_dir(heading: str, rel: str) -> str:
    k = {v: k for k, v in REL_OF.items()}[rel]
    return CLOCKWISE[(CLOCKWISE.index(heading) + k) % 4]


class Mind:
    """Drone'un kendi oluşturduğu harita/hafıza."""

    def __init__(self, n: int, cell: float):
        self.n, self.cell = n, cell
        self.known: dict[tuple, dict[str, bool | None]] = {}
        self.visits: dict[tuple, int] = {}
        self.marks: dict[tuple, int] = {}
        self.hits: set[tuple[int, int]] = set()
        self.new_hits: list[tuple[int, int]] = []

    def inside(self, c):
        return 0 <= c[0] < self.n and 0 <= c[1] < self.n

    def edge(self, c, d):
        nc = Maze.nb(c, d)
        if not self.inside(nc):
            return (c, "DIS", d)
        return tuple(sorted([c, nc]))

    def mark(self, c, d):
        e = self.edge(c, d)
        self.marks[e] = self.marks.get(e, 0) + 1

    def marks_of(self, c, d):
        return self.marks.get(self.edge(c, d), 0)

    def observe(self, c, open_map: dict[str, bool]):
        k = self.known.setdefault(c, {d: None for d in DIRS})
        for d, o in open_map.items():
            k[d] = o
            nc = Maze.nb(c, d)
            if self.inside(nc):  # komşunun karşı duvarı da bilinir
                self.known.setdefault(nc, {dd: None for dd in DIRS})[OPP[d]] = o

    def add_hits(self, pts):
        for x, y in pts:
            q = (int(round(x * 10)), int(round(y * 10)))
            if q not in self.hits:
                self.hits.add(q)
                self.new_hits.append(q)

    def snapshot(self):
        return {
            "cells": [{"c": list(c), "w": w, "v": self.visits.get(c, 0)} for c, w in self.known.items()],
            "marks": [[list(e[0]), list(e[1]) if e[1] != "DIS" else e[2], m]
                      for e, m in self.marks.items()],
        }


class Mission:
    def __init__(self, maze: Maze, world: World, llm, settings: dict, emit):
        self.maze, self.world, self.llm = maze, world, llm
        self.settings = settings
        self.emit = emit
        self.mind = Mind(maze.n, maze.cell)
        self.phase = "hazir"
        self.phase_t = 0.0
        self.cell = maze.start
        self.heading = "K"
        self.came_dir: str | None = None
        self.target_dir: str | None = None
        self.task: asyncio.Task | None = None
        self.think_started = 0.0
        self.backtrack: list[str] = []
        self.history: list[dict] = []
        self.step_no = 0
        self.started_real = None
        self.finished_real = None
        self.sim_start = 0.0
        self.sim_end = None
        self.stats = {"llm": 0, "auto": 0, "klasik": 0, "fallback": 0, "latencies": []}
        self._last_hit_t = -1.0
        self.thought = ""
        self.trail: list[list[float]] = []

    # ------------------------------------------------------------------ yardımcılar
    def set_phase(self, p):
        self.phase = p
        self.phase_t = self.world.t
        self.emit({"type": "phase", "phase": p, "label": PHASES[p]})

    def start(self):
        if self.phase != "hazir":
            return
        self.started_real = time.perf_counter()
        self.sim_start = self.world.t
        w = self.world
        w.armed = True
        w.ctrl.reset()
        p = w.pos()
        w.go_to([p[0], p[1], FLIGHT_Z], w.hold_yaw, 2.2)
        self.mind.visits[self.cell] = 1
        self.emit({"type": "log", "level": "info", "text": "Drone bırakıldı — kalkış başladı."})
        self.set_phase("kalkis")

    def elapsed(self):
        if self.started_real is None:
            return 0.0
        end = self.sim_end if self.sim_end is not None else self.world.t
        return end - self.sim_start

    # ------------------------------------------------------------------ ana döngü
    def update(self):
        w = self.world
        # lidar noktalarını sürekli haritaya işle (10 Hz)
        if w.armed and w.t - self._last_hit_t >= 0.1:
            self._last_hit_t = w.t
            self._accumulate_hits()
            p = w.pos()
            if p[2] > 0.25 and (not self.trail or
                                (p[0] - self.trail[-1][0]) ** 2 + (p[1] - self.trail[-1][1]) ** 2 > 0.0025):
                self.trail.append([round(float(p[0]), 3), round(float(p[1]), 3), round(float(p[2]), 3)])

        if self.phase == "kalkis":
            if w.segment_done() and w.settled():
                self.set_phase("algila")
        elif self.phase == "algila":
            if (w.segment_done() and w.settled(0.1, 0.15)) or w.t - self.phase_t > 1.2:
                self._scan_and_decide()
        elif self.phase == "dusun":
            if self.task and self.task.done():
                self._finish_llm()
            elif self.task is None and w.t - self.phase_t > 0.25:
                self._execute(self.target_dir)
        elif self.phase == "don":
            if w.segment_done():
                self._fly_to_target()
        elif self.phase in ("ilerle", "geri_izle"):
            if w.segment_done():
                self._arrive()
        elif self.phase == "cikis":
            if w.segment_done():
                p = w.ref[0]
                w.go_to([p[0], p[1], 0.11], w.ref[3], 2.6)
                self.set_phase("inis")
        elif self.phase == "inis":
            if w.segment_done() and w.pos()[2] < 0.16:
                w.armed = False
                self.sim_end = w.t
                self.finished_real = time.perf_counter()
                self.set_phase("tamam")
                self.emit({"type": "done", "stats": self.stats_snapshot()})

    # ------------------------------------------------------------------ algılama
    def _accumulate_hits(self):
        w = self.world
        lid = w.scan()
        p = w.pos()
        a = w.lidar_angles + w.yaw()
        hit = lid < 7.9
        xs = p[0] + lid[hit] * np.cos(a[hit])
        ys = p[1] + lid[hit] * np.sin(a[hit])
        self.mind.add_hits(zip(xs.tolist(), ys.tolist()))

    def _scan_and_decide(self):
        w = self.world
        w.scan()
        threshold = self.maze.cell * 0.5 + 0.45
        dist = {d: w.distance_world_dir(DIR_YAW[d]) for d in DIRS}
        open_map = {d: dist[d] > threshold for d in DIRS}
        self.mind.observe(self.cell, open_map)
        self.emit({"type": "scan", "cell": list(self.cell), "open": open_map,
                   "dist": {d: round(v, 2) for d, v in dist.items()}})
        self.emit({"type": "mind", **self.mind.snapshot()})

        if self.backtrack:
            d = self.backtrack.pop(0)
            self.step_no += 1
            self._record_decision(rel_dir(self.heading, d), "planlayici",
                                  "Hafızadaki haritadan geri dönüş rotası izleniyor.", 0.0)
            self._execute(d, mode="planlayici")
            return

        opts = self._options(open_map, dist)
        valid = [o for o in opts if o["valid"]]
        self.step_no += 1
        exit_opt = next((o for o in valid if o["exit"]), None)

        if not valid:
            path = self._plan_to_frontier()
            if not path:
                self.emit({"type": "log", "level": "warn", "text": "Keşfedilecek yer kalmadı!"})
                return
            self.backtrack = path[1:]
            self.emit({"type": "log", "level": "info",
                       "text": f"Tüm geçitler keşfedilmiş — hafızadan {len(path)} hücrelik geri dönüş planlandı."})
            self._record_decision(rel_dir(self.heading, path[0]), "planlayici",
                                  f"Buradan yeni yol yok; hafızadaki haritayla {len(path)} hücre geri dönülüyor.", 0.0)
            self._execute(path[0], mode="planlayici")
            return

        mode = self.settings.get("mode", "llm")
        if mode == "llm" and not self.llm.ready:
            mode = "klasik"

        user_prompt = self._build_prompt(opts, dist)
        base = {"type": "think_start", "step": self.step_no, "cell": list(self.cell),
                "heading": self.heading, "options": opts, "prompt": user_prompt}

        if len(valid) == 1:
            o = valid[0]
            self.target_dir = o["abs"]
            self.emit({**base, "mode": "otomatik"})
            self._record_decision(o["rel"], "otomatik",
                                  "Tek geçerli yol var; LLM'e sormaya gerek yok." if not o["exit"]
                                  else "Çıkış görünüyor ve tek seçenek bu!", 0.0)
            self.set_phase("dusun")
            self.task = None
            return

        if mode == "klasik":
            rel = self._tremaux(valid)
            self.target_dir = abs_dir(self.heading, rel)
            self.emit({**base, "mode": "klasik"})
            self._record_decision(rel, "klasik", self._tremaux_reason(rel, valid), 0.0)
            self.set_phase("dusun")
            self.task = None
            return

        # --- LLM ---
        self.emit({**base, "mode": "llm"})
        self.set_phase("dusun")
        actions = [o["rel"] for o in valid]
        self._valid_cache = valid

        def on_token(text):
            self.emit({"type": "think_token", "text": text})

        self.think_started = time.perf_counter()
        self.task = asyncio.get_running_loop().create_task(
            self.llm.decide(SYSTEM_PROMPT, user_prompt, actions, on_token))

    def _finish_llm(self):
        valid = self._valid_cache
        try:
            res = self.task.result()
            rel = res["action"]
            self.stats["latencies"].append(res["latency"])
            self._record_decision(rel, "llm", res["thought"], res["latency"],
                                  tokens=res["tokens"], tps=res["tps"], raw=res["raw"])
        except Exception as e:  # noqa: BLE001
            rel = self._tremaux(valid)
            self.stats["fallback"] += 1
            self._record_decision(rel, "yedek", f"LLM cevap veremedi ({type(e).__name__}); "
                                               f"klasik algoritma devraldı.", time.perf_counter() - self.think_started)
        self.task = None
        self._execute(abs_dir(self.heading, rel))

    def _record_decision(self, rel, mode, thought, latency, tokens=None, tps=None, raw=None):
        key = {"llm": "llm", "otomatik": "auto", "klasik": "klasik"}.get(mode)
        if key:
            self.stats[key] += 1
        d = abs_dir(self.heading, rel)
        nc = Maze.nb(self.cell, d)
        exit_ = not self.mind.inside(nc)
        rec = {"type": "decision", "step": self.step_no, "cell": list(self.cell), "action": rel,
               "actionTr": REL_TR[rel], "abs": d, "absTr": DIR_NAMES[d], "mode": mode,
               "thought": thought, "latency": round(latency, 3), "tokens": tokens,
               "tps": round(tps, 1) if tps else None, "raw": raw, "exit": exit_}
        self.thought = thought
        self.history.append(rec)
        self.emit(rec)

    # ------------------------------------------------------------------ seçenekler
    def _options(self, open_map, dist):
        opts = []
        here_visits = self.mind.visits.get(self.cell, 0)
        for d in CLOCKWISE:
            rel = rel_dir(self.heading, d)
            nc = Maze.nb(self.cell, d)
            is_exit = open_map[d] and not self.mind.inside(nc)
            marks = self.mind.marks_of(self.cell, d)
            came = self.came_dir is not None and d == OPP[self.came_dir]
            o = {"rel": rel, "relTr": REL_TR[rel], "abs": d, "absTr": DIR_NAMES[d],
                 "open": bool(open_map[d]), "dist": round(dist[d], 2), "marks": marks,
                 "exit": is_exit, "came": came,
                 "nbVisits": self.mind.visits.get(nc, 0) if self.mind.inside(nc) else None,
                 "nb": list(nc)}
            o["valid"] = o["open"] and (is_exit or marks < 2)
            opts.append(o)
        # Trémaux 4. kural için bilgi
        self._here_visits = here_visits
        order = {"ILERI": 0, "SAG": 1, "SOL": 2, "GERI": 3}
        opts.sort(key=lambda o: order[o["rel"]])
        return opts

    def _unexplored_hint(self):
        unv = [(i, j) for i in range(self.maze.n) for j in range(self.maze.n)
               if (i, j) not in self.mind.visits]
        if not unv:
            return "tüm hücreler ziyaret edildi"
        cx = np.mean([c[0] for c in unv]) - self.cell[0]
        cy = np.mean([c[1] for c in unv]) - self.cell[1]
        parts = []
        if cy > 0.6:
            parts.append("kuzey")
        elif cy < -0.6:
            parts.append("güney")
        if cx > 0.6:
            parts.append("doğu")
        elif cx < -0.6:
            parts.append("batı")
        where = "-".join(parts) if parts else "çevrende dağınık"
        return f"{len(unv)} hücre hiç ziyaret edilmedi; çoğu {where} tarafında"

    def _build_prompt(self, opts, dist):
        n = self.maze.n
        hv = self.mind.visits.get(self.cell, 0)
        lines = [
            f"KONUM: hücre ({self.cell[0]}, {self.cell[1]}) — labirent {n}x{n} hücre, (0,0) güneybatı köşesi",
            f"YÖNELİM: {DIR_NAMES[self.heading]} yönüne bakıyorsun",
            "BU HÜCRE: " + ("ilk kez geldin" if hv <= 1 else f"daha önce de geldin (toplam {hv}. ziyaret)"),
            f"ADIM: {self.step_no}",
            "LİDAR: " + " · ".join(
                f"{REL_LIDAR[o['rel']]} {o['dist']:.1f} m" + ("" if o["open"] else " (duvar)") for o in opts),
            "SEÇENEKLER:",
        ]
        closed = []
        for o in opts:
            if not o["open"]:
                closed.append(f"{o['rel']} (duvar)")
                continue
            if not o["valid"]:
                closed.append(f"{o['rel']} (bu geçit 2 kez geçildi, tamamen keşfedildi)")
                continue
            if o["exit"]:
                lines.append(f"- {o['rel']} → {o['absTr']}: ⚑ ÇIKIŞ! Bu açıklık labirentin dışına çıkıyor.")
                continue
            g = "hiç geçilmedi" if o["marks"] == 0 else f"{o['marks']} kez geçildi"
            nv = o["nbVisits"]
            h = "hiç gidilmedi" if not nv else f"{nv} kez gidildi"
            extra = " · geldiğin yol" if o["came"] else ""
            lines.append(f"- {o['rel']} → {o['absTr']}: {o['dist']:.1f} m açık · geçit: {g} · "
                         f"hedef hücre ({o['nb'][0]},{o['nb'][1]}): {h}{extra}")
        if closed:
            lines.append("KULLANILAMAZ: " + ", ".join(closed))
        lines.append(f"KEŞİF: {len(self.mind.visits)}/{n*n} hücre ziyaret edildi; {self._unexplored_hint()}.")
        last = [h["actionTr"] for h in self.history[-6:]]
        if last:
            lines.append("SON HAMLELER: " + ", ".join(last))
        lines.append("Hangi eylemi seçiyorsun?")
        return "\n".join(lines)

    # ------------------------------------------------------------------ klasik algoritma
    def _tremaux(self, valid):
        ex = next((o for o in valid if o["exit"]), None)
        if ex:
            return ex["rel"]
        back = next((o for o in valid if o["came"]), None)
        # Eski bir hücreye ilk kez kullanılan bir geçitten geldiysek: geri dön
        if back and self._here_visits > 1 and back["marks"] == 1:
            return back["rel"]
        pref = {"ILERI": 0, "SAG": 1, "SOL": 2, "GERI": 3}
        best = sorted(valid, key=lambda o: (o["marks"], 0 if not o["nbVisits"] else 1, pref[o["rel"]]))
        return best[0]["rel"]

    def _tremaux_reason(self, rel, valid):
        o = next(v for v in valid if v["rel"] == rel)
        if o["exit"]:
            return "Çıkış görünüyor — dışarı çık."
        if o["came"] and self._here_visits > 1:
            return "Döngü tespit edildi: ziyaret edilmiş hücreye geldim, geldiğim yoldan dönüyorum."
        if o["marks"] == 0:
            return f"Trémaux: hiç geçilmemiş geçit → {REL_TR[rel]}."
        return f"Trémaux: en az geçilmiş geçit → {REL_TR[rel]}."

    def _plan_to_frontier(self):
        """Hafızadaki haritada, keşfedilmemiş geçidi olan en yakın hücreye BFS."""
        start = self.cell
        prev = {start: None}
        q = deque([start])
        goal = None
        while q:
            c = q.popleft()
            k = self.mind.known.get(c, {})
            if c != start and any(k.get(d) and self.mind.marks_of(c, d) == 0 for d in DIRS):
                goal = c
                break
            for d in DIRS:
                nc = Maze.nb(c, d)
                if k.get(d) and self.mind.inside(nc) and nc not in prev and nc in self.mind.visits:
                    prev[nc] = (c, d)
                    q.append(nc)
        if goal is None:
            return None
        path = []
        c = goal
        while prev[c]:
            pc, d = prev[c]
            path.append(d)
            c = pc
        return list(reversed(path))

    # ------------------------------------------------------------------ hareket
    def _execute(self, d, mode=None):
        self.target_dir = d
        w = self.world
        cur = w.ref[3]
        target_yaw = DIR_YAW[d]
        dyaw = abs((target_yaw - cur + math.pi) % (2 * math.pi) - math.pi)
        if dyaw > 0.05:
            w.go_to(w.ref[0].copy(), target_yaw, 0.35 + 0.45 * dyaw / (math.pi / 2))
            self.set_phase("don")
            self._after_turn_mode = mode
        else:
            self._after_turn_mode = mode
            self._fly_to_target()

    def _fly_to_target(self):
        d = self.target_dir
        w = self.world
        self.heading = d
        nc = Maze.nb(self.cell, d)
        self.mind.mark(self.cell, d)
        if not self.mind.inside(nc):
            px, py = self.maze.outside_point(1.0)
            w.go_to([px, py, FLIGHT_Z], DIR_YAW[d], 2.4)
            self.emit({"type": "exit_found", "cell": list(self.cell)})
            self.emit({"type": "log", "level": "success", "text": "ÇIKIŞ BULUNDU! Drone labirentten çıkıyor."})
            self.set_phase("cikis")
            return
        cx, cy = self.maze.center(nc)
        w.go_to([cx, cy, FLIGHT_Z], DIR_YAW[d], 1.75)
        self.emit({"type": "move", "from": list(self.cell), "to": list(nc), "dir": d})
        self.set_phase("geri_izle" if self._after_turn_mode == "planlayici" else "ilerle")

    def _arrive(self):
        d = self.target_dir
        self.cell = Maze.nb(self.cell, d)
        self.came_dir = d
        self.mind.visits[self.cell] = self.mind.visits.get(self.cell, 0) + 1
        self.set_phase("algila")

    # ------------------------------------------------------------------ istatistik
    def stats_snapshot(self):
        lat = self.stats["latencies"]
        return {
            "time": round(self.elapsed(), 1),
            "steps": len(self.history),
            "llm": self.stats["llm"],
            "auto": self.stats["auto"],
            "klasik": self.stats["klasik"],
            "fallback": self.stats["fallback"],
            "avgLatency": round(sum(lat) / len(lat), 3) if lat else None,
            "visited": len(self.mind.visits),
            "cells": self.maze.n ** 2,
            "distance": round(self.world.distance, 1),
            "collisions": self.world.collisions,
            "shortest": self.maze.shortest_path_len,
        }
