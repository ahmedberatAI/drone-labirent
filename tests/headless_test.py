"""Arayüzsüz (headless) test: simülasyonu tarayıcı olmadan, olabildiğince hızlı koşturur.

Çalıştırma (proje klasöründen):
    .venv\\Scripts\\python.exe -m tests.headless_test

Yaptıkları:
  1. Labirent üretimi: her tohumda (seed) çıkışa yol var mı, en kısa yol doğru mu?
  2. Klasik (Trémaux) modda tam uçuş: drone çıkışı buluyor mu, çarpışma var mı,
     karar sayısı README'deki tabloyla aynı mı?
  3. LLM istemcisi: Ollama yokken uygulama çökmeden "hata" durumuna geçiyor mu?
  4. LLM karar ayrıştırma: sahte bir Ollama sunucusuyla geçerli, kesik ve geçersiz cevaplar.
"""
from __future__ import annotations

import asyncio
import json
import platform
import sys
import time

import mujoco
import numpy as np
from aiohttp import web

from app import llm as llm_mod
from app.maze import Maze
from app.mission import Mission
from app.physics import World

# README "Test sonuçları" tablosundaki klasik (Trémaux) satırları: (boyut, tohum) -> karar sayısı
README_KLASIK = {(6, 2): 39, (6, 5): 57, (6, 42): 33, (7, 73895): 41}
README_EN_KISA = {(6, 2): 11, (6, 5): 17, (6, 42): 13, (7, 73895): 17}
EK_LABIRENTLER = [(6, 7), (6, 100), (6, 2024), (6, 31337), (8, 11), (8, 999)]
SIM_LIMIT_S = 900.0  # simülasyon saniyesi


class _NoLLM:
    ready = False


def labirent_kontrol(n, seed):
    m = Maze(n, seed=seed)
    dist = m.bfs(m.start)
    hepsi_erisilebilir = len(dist) == n * n
    cikis_acik = not m.walls[m.exit_cell][m.exit_dir]
    en_kisa_dogru = m.shortest_path_len == dist[m.exit_cell] + 1
    return m, hepsi_erisilebilir and cikis_acik and en_kisa_dogru


def ucus(n, seed):
    maze = Maze(n, seed=seed)
    world = World(maze)
    events = []
    mission = Mission(maze, world, _NoLLM(), {"mode": "klasik"}, events.append)
    t0 = time.perf_counter()
    mission.start()
    while mission.phase != "tamam" and world.t < SIM_LIMIT_S:
        world.step(5)
        mission.update()
    wall = time.perf_counter() - t0
    st = mission.stats_snapshot()
    modes = {}
    for h in mission.history:
        modes[h["mode"]] = modes.get(h["mode"], 0) + 1
    hatalar = [e for e in events if e.get("type") == "log" and e.get("level") in ("warn", "error")]
    return {
        "n": n, "seed": seed, "tamam": mission.phase == "tamam", "faz": mission.phase,
        "karar": st["steps"], "en_kisa": st["shortest"], "carpisma": st["collisions"],
        "sim_s": round(world.t, 1), "gercek_s": round(wall, 1),
        "hiz_kati": round(world.t / wall, 1) if wall else None,
        "ziyaret": f"{st['visited']}/{st['cells']}", "mesafe_m": st["distance"],
        "modlar": modes, "uyari": [e["text"] for e in hatalar],
    }


async def ollama_yokken():
    # Var olmayan bir adrese bağlanmayı dene; Ollama kurulu değilse "hata" durumuna geçmeli.
    llm_mod.OLLAMA_URL = "http://127.0.0.1:59999"
    durumlar = []
    c = llm_mod.LLMClient(on_status=lambda s: durumlar.append(s["status"]))
    await c.start()
    await c.close()
    return c.status, c.detail


async def sahte_ollama_testi():
    """Ollama'nın /api/chat akış biçimini taklit eden küçük bir sunucu."""
    cevaplar = {
        "gecerli": ['{"dusunce": "Sağdaki hücre hiç ', 'ziyaret edilmedi.", "eylem": "SAG"}'],
        "kesik": ['{"dusunce": "Sola gidiyorum", "eylem": "SOL"'],   # kapanış parantezi yok
        "gecersiz": ['{"dusunce": "Duvara gir", "eylem": "GERI"}'],  # izin verilmeyen eylem
    }
    sira = []

    async def chat(request):
        body = await request.json()
        sira.append(body)
        parcalar = cevaplar[body["messages"][1]["content"]]
        resp = web.StreamResponse()
        await resp.prepare(request)
        for p in parcalar:
            await resp.write((json.dumps({"message": {"content": p}, "done": False}) + "\n").encode())
        await resp.write((json.dumps({"message": {"content": ""}, "done": True,
                                      "eval_count": 20, "eval_duration": 4e8}) + "\n").encode())
        await resp.write_eof()
        return resp

    app = web.Application()
    app.router.add_post("/api/chat", chat)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 59998)
    await site.start()
    llm_mod.OLLAMA_URL = "http://127.0.0.1:59998"
    c = llm_mod.LLMClient()
    sonuc = {}
    try:
        for ad in cevaplar:
            try:
                r = await c.decide("sistem", ad, ["ILERI", "SAG", "SOL"])
                sonuc[ad] = f"eylem={r['action']}, gerekçe={r['thought']!r}"
            except Exception as e:  # noqa: BLE001
                sonuc[ad] = f"{type(e).__name__}: {e}"
        sema = sira[0]["format"]["properties"]["eylem"]["enum"]
    finally:
        await c.close()
        await runner.cleanup()
    return sonuc, sema


def main():
    print(f"Python {sys.version.split()[0]} · MuJoCo {mujoco.__version__} · NumPy {np.__version__} · "
          f"{platform.system()} {platform.release()} · {platform.processor()}")
    basarisiz = 0

    print("\n[1] Labirent üretimi (100 tohum × 4 boyut)")
    kotu = [(n, s) for n in (5, 6, 7, 8) for s in range(1, 101) if not labirent_kontrol(n, s)[1]]
    print("    sorunlu labirent:", kotu or "yok")
    basarisiz += bool(kotu)

    print("\n[2] Klasik (Trémaux) modda tam uçuş")
    print("    boyut | tohum | sonuç | karar (README) | en kısa | çarpışma | sim s | gerçek s | hız katı")
    for n, seed in list(README_KLASIK) + EK_LABIRENTLER:
        r = ucus(n, seed)
        beklenen = README_KLASIK.get((n, seed))
        kisa_beklenen = README_EN_KISA.get((n, seed))
        ok = r["tamam"] and r["carpisma"] == 0
        if beklenen is not None:
            ok = ok and r["karar"] == beklenen and r["en_kisa"] == kisa_beklenen
        basarisiz += not ok
        print(f"    {n}x{n} | {seed} | {'GEÇTİ' if ok else 'KALDI'} ({r['faz']}) | "
              f"{r['karar']} ({beklenen if beklenen is not None else '-'}) | {r['en_kisa']} | "
              f"{r['carpisma']} | {r['sim_s']} | {r['gercek_s']} | {r['hiz_kati']}x | "
              f"ziyaret {r['ziyaret']} | {r['modlar']}" + (f" | uyarı: {r['uyari']}" if r["uyari"] else ""))

    print("\n[3] Ollama yokken LLM istemcisi")
    status, detail = asyncio.run(ollama_yokken())
    print(f"    durum={status!r}, mesaj={detail!r}")
    basarisiz += status != "hata"

    print("\n[4] LLM cevap ayrıştırma (sahte Ollama sunucusu)")
    sonuc, sema = asyncio.run(sahte_ollama_testi())
    print(f"    JSON şemasındaki izinli eylemler: {sema}")
    for ad, s in sonuc.items():
        print(f"    {ad:9s} → {s}")
    beklenen_ok = (sonuc["gecerli"].startswith("eylem=SAG") and sonuc["kesik"].startswith("eylem=SOL")
                   and sonuc["gecersiz"].startswith("ValueError"))
    basarisiz += not beklenen_ok

    print(f"\nSONUÇ: {'TÜM TESTLER GEÇTİ' if not basarisiz else f'{basarisiz} test başarısız'}")
    return 1 if basarisiz else 0


if __name__ == "__main__":
    raise SystemExit(main())
