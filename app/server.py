"""Web sunucusu: simülasyonu gerçek zamanlı çalıştırır, arayüze WebSocket ile yayınlar.

Çalıştırma:  python -m app.server   (tarayıcı otomatik açılır)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import time
import traceback
import webbrowser

from aiohttp import WSMsgType, web

from .llm import LLMClient
from .maze import Maze
from .mission import PHASES, SYSTEM_PROMPT, Mission
from .physics import LIDAR_RANGE, LIDAR_RAYS, TIMESTEP, World

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
TICK = 1 / 60


def r3(v):
    return [round(float(x), 3) for x in v]


class Sim:
    def __init__(self):
        self.clients: set[web.WebSocketResponse] = set()
        self.events: list[dict] = []
        self.settings = {"mode": "llm", "speed": 1.0, "size": 6, "seed": None}
        self.llm = LLMClient(on_status=lambda s: self.emit({"type": "llm", **s}))
        self.paused = False
        self.frame = 0
        self.new_maze()

    # ------------------------------------------------------------------ yönetim
    def emit(self, e):
        self.events.append(e)

    def new_maze(self, seed=None, size=None):
        old = getattr(self, "mission", None)
        if old and old.task and not old.task.done():
            old.task.cancel()
        if size:
            self.settings["size"] = int(size)
        self.maze = Maze(self.settings["size"], seed=seed)
        self.settings["seed"] = self.maze.seed
        self.world = World(self.maze)
        self.mission = Mission(self.maze, self.world, self.llm, self.settings, self.emit)
        self.acc = 0.0
        self.paused = False
        self.events.clear()

    def init_msg(self):
        m = self.mission
        return {
            "type": "init",
            "maze": self.maze.to_dict(),
            "settings": self.settings,
            "llm": self.llm.snapshot(),
            "system": SYSTEM_PROMPT,
            "phase": m.phase,
            "phaseLabel": PHASES[m.phase],
            "history": m.history,
            "mind": m.mind.snapshot(),
            "hits": [list(h) for h in m.mind.hits],
            "lidarRays": LIDAR_RAYS,
            "lidarRange": LIDAR_RANGE,
            "paused": self.paused,
            "stats": m.stats_snapshot(),
            "trail": m.trail,
            "exitFound": m.phase in ("cikis", "inis", "tamam"),
        }

    def state_msg(self):
        w, m = self.world, self.mission
        roll, pitch, yaw = w.rpy()
        msg = {
            "type": "state",
            "t": round(w.t, 3),
            "p": r3(w.pos()),
            "q": r3(w.data.qpos[3:7]),
            "v": r3(w.vel()),
            "rpy": [round(math.degrees(a), 1) for a in (roll, pitch, yaw)],
            "motors": r3(w.motors),
            "ref": r3(w.ref[0]),
            "armed": w.armed,
            "phase": m.phase,
            "elapsed": round(m.elapsed(), 1),
            "paused": self.paused,
        }
        if self.frame % 3 == 0:
            w.scan()
            msg["lidar"] = [round(float(x), 2) for x in w.lidar]
            msg["yaw"] = round(w.yaw(), 4)
        if m.mind.new_hits:
            msg["hits"] = [list(h) for h in m.mind.new_hits]
            m.mind.new_hits.clear()
        if self.frame % 15 == 0:
            msg["stats"] = m.stats_snapshot()
        return msg

    async def broadcast(self, obj):
        if not self.clients:
            return
        s = json.dumps(obj, ensure_ascii=False)
        dead = []
        for ws in self.clients:
            try:
                await ws.send_str(s)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    # ------------------------------------------------------------------ komutlar
    async def command(self, msg):
        cmd = msg.get("cmd")
        if cmd == "start":
            self.mission.start()
        elif cmd == "reset":
            self.new_maze(seed=self.maze.seed)
            await self.broadcast(self.init_msg())
        elif cmd == "new":
            self.new_maze(seed=msg.get("seed"), size=msg.get("size"))
            await self.broadcast(self.init_msg())
        elif cmd == "pause":
            self.paused = not self.paused
        elif cmd == "speed":
            self.settings["speed"] = max(0.25, min(8.0, float(msg.get("value", 1))))
        elif cmd == "mode":
            if msg.get("value") in ("llm", "klasik"):
                self.settings["mode"] = msg["value"]
        await self.broadcast({"type": "settings", "settings": self.settings, "paused": self.paused})

    # ------------------------------------------------------------------ döngü
    async def run(self):
        asyncio.get_running_loop().create_task(self.llm.start())
        nxt = time.perf_counter()
        while True:
            try:
                if not self.paused:
                    self.acc += TICK * self.settings["speed"] / TIMESTEP
                    n = int(self.acc)
                    self.acc -= n
                    while n > 0:
                        k = min(5, n)
                        self.world.step(k)
                        self.mission.update()
                        n -= k
                self.frame += 1
                state = self.state_msg()
                evs, self.events = self.events, []
                for e in evs:
                    await self.broadcast(e)
                await self.broadcast(state)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                self.emit({"type": "log", "level": "error", "text": "Simülasyon hatası (konsola bakın)."})
            nxt += TICK
            delay = nxt - time.perf_counter()
            if delay < -0.25:
                nxt = time.perf_counter()
                delay = 0
            await asyncio.sleep(max(0.0, delay))


async def ws_handler(request):
    sim: Sim = request.app["sim"]
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    sim.clients.add(ws)
    await ws.send_str(json.dumps(sim.init_msg(), ensure_ascii=False))
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    await sim.command(json.loads(msg.data))
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
    finally:
        sim.clients.discard(ws)
    return ws


async def index(_request):
    return web.FileResponse(os.path.join(WEB, "index.html"),
                            headers={"Cache-Control": "no-store"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    @web.middleware
    async def no_cache(request, handler):
        resp = await handler(request)
        if request.path != "/ws":
            resp.headers["Cache-Control"] = "no-store"
        return resp

    sim = Sim()
    app = web.Application(middlewares=[no_cache])
    app["sim"] = sim
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_static("/", WEB, show_index=False)

    async def on_startup(app):
        app["loop_task"] = asyncio.get_running_loop().create_task(sim.run())
        url = f"http://127.0.0.1:{args.port}/"
        print(f"\n  LLM Labirent Dronu çalışıyor →  {url}\n  Kapatmak için bu pencereyi kapatın (Ctrl+C).\n")
        if not args.no_browser:
            webbrowser.open(url)

    async def on_cleanup(app):
        app["loop_task"].cancel()
        await sim.llm.close()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    web.run_app(app, host="127.0.0.1", port=args.port, print=None)


if __name__ == "__main__":
    main()
