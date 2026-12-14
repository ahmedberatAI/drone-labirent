"""Labirent Pilotu için otomatik testler (Ollama/LLM gerektirmez).

Çalıştırma:  python -m unittest tests.test_simulasyon -v
Klasik (Trémaux) modda gerçek MuJoCo fiziğiyle uçuşu baştan sona simüle eder.
"""
from __future__ import annotations

import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.maze import DIRS, OPP, Maze  # noqa: E402
from app.physics import TIMESTEP  # noqa: E402
from app.server import TICK, Sim  # noqa: E402

MAX_SIM = 900.0
FLIGHT_CASES = [(6, 2), (6, 5), (6, 42), (7, 73895), (5, 7), (7, 21), (8, 11)]


def run_mission(size: int, seed: int, mode: str = "klasik") -> dict:
    """Bir görevi sunucu döngüsüyle aynı adımlarla, LLM olmadan sonuna kadar çalıştırır."""

    async def _run():
        sim = Sim()
        sim.settings.update(mode=mode, speed=1.0)
        sim.new_maze(seed=seed, size=size)
        m, w = sim.mission, sim.world
        m.start()
        acc = 0.0
        while m.phase != "tamam" and w.t < MAX_SIM:
            acc += TICK / TIMESTEP
            n = int(acc)
            acc -= n
            while n > 0:
                k = min(5, n)
                w.step(k)
                m.update()
                n -= k
            await asyncio.sleep(0)
        return {"phase": m.phase, "cell": m.cell, "exit": sim.maze.exit_cell,
                **m.stats_snapshot()}

    return asyncio.run(_run())


class MazeTests(unittest.TestCase):
    def test_deterministic(self):
        a, b = Maze(6, seed=42), Maze(6, seed=42)
        self.assertEqual(a.walls, b.walls)
        self.assertEqual(a.exit_cell, b.exit_cell)

    def test_walls_consistent_and_connected(self):
        for n in (4, 5, 6, 7, 8):
            for seed in range(1, 30):
                mz = Maze(n, seed=seed)
                for c, ws in mz.walls.items():
                    for d in DIRS:
                        nc = Maze.nb(c, d)
                        if mz.inside(nc):
                            self.assertEqual(ws[d], mz.walls[nc][OPP[d]], (n, seed, c, d))
                dist = mz.bfs(mz.start)
                self.assertEqual(len(dist), n * n, f"bağlantısız hücre: n={n} seed={seed}")

    def test_single_exit_on_border(self):
        for seed in range(1, 30):
            mz = Maze(6, seed=seed)
            exits = [(c, d) for c, ws in mz.walls.items() for d in DIRS
                     if not ws[d] and not mz.inside(Maze.nb(c, d))]
            self.assertEqual(exits, [(mz.exit_cell, mz.exit_dir)])
            self.assertEqual(mz.shortest_path_len, mz.bfs(mz.start)[mz.exit_cell] + 1)


class FlightTests(unittest.TestCase):
    results: dict = {}

    def test_classic_mode_solves_mazes(self):
        for size, seed in FLIGHT_CASES:
            with self.subTest(size=size, seed=seed):
                r = run_mission(size, seed)
                FlightTests.results[(size, seed)] = r
                self.assertEqual(r["phase"], "tamam", f"görev bitmedi: {r}")
                self.assertEqual(r["collisions"], 0)
                self.assertGreaterEqual(r["steps"], r["shortest"])
                self.assertEqual(r["fallback"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
