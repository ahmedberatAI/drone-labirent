"""Demo kaydedici: gerçek görevleri çalıştırıp arayüzün göreceği mesaj akışını dosyaya yazar.

GitHub Pages gibi statik bir sitede Python, MuJoCo ve LLM çalışamaz. Bu betik görevleri
yerelde (gerçek fizik + gerçek qwen3.5:9b ile) bir kez çalıştırır ve sunucunun WebSocket'ten
göndereceği mesajları sırasıyla kaydeder. Arayüz `?demo` modunda bu kayıtları oynatır.

Çalıştırma:  python -m app.record_demo            (web/demo/ altına yazar)
             python -m app.record_demo 6:2 6:5   (yalnızca belirli boyut:tohum çiftleri)

LLM'in düşünme süresi gerçek zamanlı, uçuşun geri kalanı hızlandırılmış simüle edilir;
kayıttaki simülasyon saati her iki durumda da gerçek zamanla aynıdır.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time

from .physics import TIMESTEP
from .server import ROOT, TICK, Sim

OUT = os.path.join(ROOT, "web", "demo")
# (boyut, tohum) — ilk sıradaki demo açılışında gösterilir
DEFAULT_RUNS = [(6, 2), (6, 5), (5, 7), (7, 21), (8, 11)]
MODES = ("llm", "klasik")
AFTER_DONE = 2.5      # inişten sonra kaydedilecek süre (s)
MAX_SIM = 900.0       # güvenlik sınırı (s)


async def record_one(sim: Sim, size: int, seed: int, mode: str) -> dict:
    sim.settings.update(mode=mode, speed=1.0)
    sim.new_maze(seed=seed, size=size)
    # init_msg canlı listelere (geçmiş, rota) referans verir: o anki hâlini dondur
    init = json.loads(json.dumps(sim.init_msg(), ensure_ascii=False))
    msgs: list[dict] = []
    m, w = sim.mission, sim.world
    sim.frame = 0
    acc = 0.0
    m.start()
    done_t = None
    think_wall = think_sim = None
    while True:
        acc += TICK / TIMESTEP
        n = int(acc)
        acc -= n
        while n > 0:
            k = min(5, n)
            w.step(k)
            m.update()
            n -= k
        state = sim.state_msg()
        sim.frame += 1
        evs, sim.events = sim.events, []
        for e in evs:
            if e.get("type") == "llm":
                continue
            if e.get("type") == "done":
                done_t = w.t
            msgs.append(e)
        msgs.append(state)

        thinking = m.phase == "dusun" and m.task is not None
        if thinking:
            # LLM gerçek zamanlı düşünür: simülasyon saatini duvar saatine kilitle
            if think_wall is None:
                think_wall, think_sim = time.perf_counter(), w.t
            delay = think_wall + (w.t - think_sim) - time.perf_counter()
            await asyncio.sleep(max(0.0, delay))
        else:
            think_wall = None
            await asyncio.sleep(0)

        if done_t is not None and w.t - done_t > AFTER_DONE:
            break
        if w.t > MAX_SIM:
            print("  ! zaman sınırı aşıldı", file=sys.stderr)
            break

    stats = m.stats_snapshot()
    return {"size": size, "seed": sim.maze.seed, "mode": mode, "stats": stats,
            "model": sim.llm.model, "init": init, "msgs": compact(msgs)}


STATE_DROP = ("ref", "phase", "paused")   # arayüzün durum mesajında kullanmadığı alanlar
CARRY = ("lidar", "yaw", "hits", "stats")  # atlanan karelerden bir sonrakine taşınanlar


def compact(msgs: list[dict]) -> list[dict]:
    """Durum mesajlarını 60 Hz'den 30 Hz'e indirir; olay mesajlarına dokunmaz.

    Arayüz drone'u zaten yumuşatarak çizdiği için fark görünmez, dosya boyutu yarıya iner.
    Atlanan karedeki lidar/isabet/istatistik verisi bir sonraki kareye taşınır.
    """
    out, carry, n = [], {}, 0
    for m in msgs:
        if m.get("type") != "state":
            out.append(m)
            continue
        m = {k: v for k, v in m.items() if k not in STATE_DROP}
        n += 1
        if n % 2:
            for k in CARRY:
                if k in m:
                    if k == "hits":
                        carry.setdefault("hits", []).extend(m[k])
                    else:
                        carry[k] = m[k]
            continue
        for k, v in carry.items():
            if k == "hits":
                m["hits"] = v + m.get("hits", [])
            else:
                m.setdefault(k, v)
        carry = {}
        out.append(m)
    return out


async def main(runs):
    os.makedirs(OUT, exist_ok=True)
    sim = Sim()
    print("Ollama başlatılıyor…")
    await sim.llm.start()
    if not sim.llm.ready:
        print(f"LLM hazır değil: {sim.llm.detail}", file=sys.stderr)
        await sim.llm.close()
        sys.exit(1)
    index = []
    try:
        for size, seed in runs:
            for mode in MODES:
                t0 = time.perf_counter()
                rec = await record_one(sim, size, seed, mode)
                name = f"{size}x{size}-{seed}-{mode}.json"
                with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
                    json.dump(rec, f, ensure_ascii=False, separators=(",", ":"))
                st = rec["stats"]
                kb = os.path.getsize(os.path.join(OUT, name)) / 1024
                print(f"  {name:28s} karar={st['steps']:3d} llm={st['llm']:3d} yedek={st['fallback']} "
                      f"carpisma={st['collisions']} sure={st['time']:.1f}s  {kb:,.0f} KB  "
                      f"({time.perf_counter() - t0:.0f}s)")
                index.append({"file": name, "size": size, "seed": rec["seed"], "mode": mode,
                              "steps": st["steps"], "shortest": st.get("shortest"),
                              "time": st["time"]})
    finally:
        await sim.llm.close()
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"model": sim.llm.model, "runs": index}, f, ensure_ascii=False, indent=1)
    print(f"Bitti: {len(index)} kayıt → {OUT}")


if __name__ == "__main__":
    args = sys.argv[1:]
    runs = [tuple(int(x) for x in a.split(":")) for a in args] if args else DEFAULT_RUNS
    asyncio.run(main(runs))
