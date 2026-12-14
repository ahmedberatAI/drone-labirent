"""Labirent üretimi.

Izgara tabanlı labirent: n x n hücre, her hücre `cell` metre.
Hücre (i, j): i = x yönündeki sütun, j = y yönündeki satır.
Yönler: K (Kuzey, +y), D (Doğu, +x), G (Güney, -y), B (Batı, -x).
"""
from __future__ import annotations

import random
from collections import deque

DIRS = {"K": (0, 1), "D": (1, 0), "G": (0, -1), "B": (-1, 0)}
OPP = {"K": "G", "G": "K", "D": "B", "B": "D"}
CLOCKWISE = ["K", "D", "G", "B"]
DIR_NAMES = {"K": "Kuzey", "D": "Doğu", "G": "Güney", "B": "Batı"}
# Yönün dünya açısı (radyan, +x'ten saat yönünün tersine)
DIR_YAW = {"D": 0.0, "K": 1.5707963267948966, "B": 3.141592653589793, "G": -1.5707963267948966}


class Maze:
    def __init__(self, n: int = 6, seed: int | None = None, braid: float = 0.12,
                 cell: float = 2.0, wall_t: float = 0.12, wall_h: float = 1.6):
        self.n = n
        self.cell = cell
        self.wall_t = wall_t
        self.wall_h = wall_h
        self.seed = seed if seed is not None else random.randrange(1, 999_999)
        rng = random.Random(self.seed)

        self.walls = {(i, j): {d: True for d in DIRS} for i in range(n) for j in range(n)}

        # 1) Derinlik öncelikli geri izleme ile "mükemmel" labirent
        self.start = (0, 0)
        stack, seen = [self.start], {self.start}
        while stack:
            c = stack[-1]
            nbrs = []
            for d in DIRS:
                nc = self.nb(c, d)
                if self.inside(nc) and nc not in seen:
                    nbrs.append((d, nc))
            if not nbrs:
                stack.pop()
                continue
            d, nc = rng.choice(nbrs)
            self._open(c, d)
            seen.add(nc)
            stack.append(nc)

        # 2) Birkaç iç duvarı kaldır -> döngüler (karar noktaları daha ilginç olur)
        interior = [(c, d) for c in self.walls for d in ("K", "D")
                    if self.walls[c][d] and self.inside(self.nb(c, d))]
        rng.shuffle(interior)
        for c, d in interior[: int(len(interior) * braid)]:
            self._open(c, d)

        # 3) Çıkış: başlangıca yol mesafesi en uzak kenar hücrelerinden biri
        dist = self.bfs(self.start)
        cands = []
        for c in self.walls:
            if c == self.start:
                continue
            for d in DIRS:
                if not self.inside(self.nb(c, d)):
                    cands.append((dist[c], c, d))
        cands.sort(key=lambda x: -x[0])
        top = cands[: max(1, len(cands) // 6)]
        _, self.exit_cell, self.exit_dir = rng.choice(top)
        self.walls[self.exit_cell][self.exit_dir] = False
        self.shortest_path_len = dist[self.exit_cell] + 1

    # ------------------------------------------------------------------ yardımcılar
    def inside(self, c) -> bool:
        return 0 <= c[0] < self.n and 0 <= c[1] < self.n

    @staticmethod
    def nb(c, d):
        dx, dy = DIRS[d]
        return (c[0] + dx, c[1] + dy)

    def _open(self, c, d):
        self.walls[c][d] = False
        nc = self.nb(c, d)
        if self.inside(nc):
            self.walls[nc][OPP[d]] = False

    def bfs(self, s):
        dist = {s: 0}
        q = deque([s])
        while q:
            c = q.popleft()
            for d in DIRS:
                nc = self.nb(c, d)
                if not self.walls[c][d] and self.inside(nc) and nc not in dist:
                    dist[nc] = dist[c] + 1
                    q.append(nc)
        return dist

    def center(self, c):
        return ((c[0] + 0.5) * self.cell, (c[1] + 0.5) * self.cell)

    def cell_of(self, x, y):
        return (int(x // self.cell), int(y // self.cell))

    def outside_point(self, dist_cells: float = 1.0):
        """Çıkışın dışında, iniş pistinin merkezi."""
        cx, cy = self.center(self.exit_cell)
        dx, dy = DIRS[self.exit_dir]
        return (cx + dx * self.cell * dist_cells, cy + dy * self.cell * dist_cells)

    # ------------------------------------------------------------------ geometri
    def wall_boxes(self):
        """Duvarları birleştirilmiş kutular olarak döndürür: (cx, cy, hx, hy)."""
        C, t = self.cell, self.wall_t
        horiz = {}  # j -> x-segment indeksleri (y = j*C çizgisi)
        vert = {}   # i -> y-segment indeksleri (x = i*C çizgisi)
        for (i, j), w in self.walls.items():
            if w["G"]:
                horiz.setdefault(j, set()).add(i)
            if w["K"] and j == self.n - 1:
                horiz.setdefault(j + 1, set()).add(i)
            if w["B"]:
                vert.setdefault(i, set()).add(j)
            if w["D"] and i == self.n - 1:
                vert.setdefault(i + 1, set()).add(j)
        boxes = []
        for j, segs in horiz.items():
            for a, b in _runs(sorted(segs)):
                x0, x1 = a * C, (b + 1) * C
                boxes.append(((x0 + x1) / 2, j * C, (x1 - x0) / 2 + t / 2, t / 2))
        for i, segs in vert.items():
            for a, b in _runs(sorted(segs)):
                y0, y1 = a * C, (b + 1) * C
                boxes.append((i * C, (y0 + y1) / 2, t / 2, (y1 - y0) / 2 + t / 2))
        return boxes

    def to_dict(self):
        return {
            "n": self.n,
            "cell": self.cell,
            "wallT": self.wall_t,
            "wallH": self.wall_h,
            "seed": self.seed,
            "start": list(self.start),
            "exitCell": list(self.exit_cell),
            "exitDir": self.exit_dir,
            "pad": list(self.outside_point()),
            "boxes": [list(b) for b in self.wall_boxes()],
            "shortest": self.shortest_path_len,
        }


def _runs(xs):
    if not xs:
        return []
    out, a, prev = [], xs[0], xs[0]
    for x in xs[1:]:
        if x == prev + 1:
            prev = x
            continue
        out.append((a, prev))
        a = prev = x
    out.append((a, prev))
    return out
