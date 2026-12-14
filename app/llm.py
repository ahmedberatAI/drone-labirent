"""Yerel LLM (Ollama) bağlantısı.

- Ollama sunucusu kapalıysa bulur ve arka planda başlatır.
- Modeli önceden GPU'ya yükler (ilk karar beklemesin diye).
- Kararları akış (stream) halinde alır; cevap JSON şemasıyla kısıtlanır,
  yani model yalnızca o an geçerli olan eylemlerden birini seçebilir.
"""
from __future__ import annotations

import asyncio
import glob
import json
import os
import re
import shutil
import subprocess
import time

import aiohttp

OLLAMA_URL = os.environ.get("LABIRENT_OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("LABIRENT_MODEL", "qwen3.5:9b")
OPTIONS = {"temperature": 0.2, "num_ctx": 4096, "num_predict": 400, "top_p": 0.9}
KEEP_ALIVE = "2h"


def _model_dir_has(models_dir: str, model: str) -> bool:
    name, _, tag = model.partition(":")
    return os.path.exists(os.path.join(models_dir, "manifests", "registry.ollama.ai",
                                       "library", name, tag or "latest"))


def find_ollama() -> tuple[str | None, str | None]:
    """(ollama.exe yolu, OLLAMA_MODELS klasörü veya None) döndürür."""
    local = os.environ.get("LOCALAPPDATA", "")
    exes = []
    if os.environ.get("OLLAMA_EXE"):
        exes.append(os.environ["OLLAMA_EXE"])
    w = shutil.which("ollama")
    if w:
        exes.append(w)
    exes.append(os.path.join(local, "Programs", "Ollama", "ollama.exe"))
    exes += sorted(glob.glob(os.path.join(local, "Packages", "*", "LocalCache", "Local",
                                          "*", "ollama", "*", "bin", "ollama.exe")), reverse=True)
    exe = next((e for e in exes if e and os.path.exists(e)), None)

    models = None
    if not os.environ.get("OLLAMA_MODELS"):
        default = os.path.join(os.path.expanduser("~"), ".ollama", "models")
        if not _model_dir_has(default, MODEL):
            for cand in glob.glob(os.path.join(local, "Packages", "*", "LocalCache", "Local",
                                               "*", "ollama", "models")):
                if _model_dir_has(cand, MODEL):
                    models = cand
                    break
    return exe, models


class LLMClient:
    def __init__(self, on_status=None):
        self.status = "baslatiliyor"
        self.detail = "Ollama aranıyor…"
        self.ready = False
        self.model = MODEL
        self.load_seconds = None
        self.vram_gb = None
        self._proc: subprocess.Popen | None = None
        self._on_status = on_status or (lambda s: None)
        self._session: aiohttp.ClientSession | None = None

    def _set(self, status, detail):
        self.status, self.detail = status, detail
        self.ready = status == "hazir"
        self._on_status(self.snapshot())

    def snapshot(self):
        return {"status": self.status, "detail": self.detail, "model": self.model,
                "loadSeconds": self.load_seconds, "vramGb": self.vram_gb}

    async def session(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None))
        return self._session

    async def _alive(self) -> bool:
        try:
            s = await self.session()
            async with s.get(f"{OLLAMA_URL}/api/version", timeout=aiohttp.ClientTimeout(total=2)) as r:
                return r.status == 200
        except Exception:
            return False

    async def start(self):
        """Sunucuyu hazırla + modeli ısıt. Uzun sürebilir; arka planda çağrılır."""
        try:
            if not await self._alive():
                exe, models = find_ollama()
                if not exe:
                    self._set("hata", "Ollama bulunamadı. ollama.com adresinden kurun.")
                    return
                env = os.environ.copy()
                if models:
                    env["OLLAMA_MODELS"] = models
                self._set("baslatiliyor", "Ollama sunucusu başlatılıyor…")
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                self._proc = subprocess.Popen([exe, "serve"], env=env, creationflags=flags,
                                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(60):
                    if await self._alive():
                        break
                    await asyncio.sleep(0.5)
                else:
                    self._set("hata", "Ollama sunucusu açılmadı.")
                    return

            s = await self.session()
            async with s.get(f"{OLLAMA_URL}/api/tags") as r:
                tags = await r.json()
            names = [m.get("name") for m in tags.get("models", [])]
            if self.model not in names:
                self._set("hata", f"{self.model} modeli yüklü değil. Komut: ollama pull {self.model}")
                return

            self._set("yukleniyor", f"{self.model} ekran kartına yükleniyor…")
            t0 = time.perf_counter()
            body = {"model": self.model, "messages": [{"role": "user", "content": "hazır mısın?"}],
                    "stream": False, "think": False, "keep_alive": KEEP_ALIVE,
                    "options": {**OPTIONS, "num_predict": 1}}
            async with s.post(f"{OLLAMA_URL}/api/chat", json=body) as r:
                await r.read()
            self.load_seconds = round(time.perf_counter() - t0, 1)
            try:
                async with s.get(f"{OLLAMA_URL}/api/ps") as r:
                    ps = await r.json()
                for m in ps.get("models", []):
                    if m.get("name") == self.model:
                        self.vram_gb = round(m.get("size_vram", 0) / 1e9, 1)
            except Exception:
                pass
            self._set("hazir", f"{self.model} hazır")
        except Exception as e:  # noqa: BLE001
            self._set("hata", f"LLM hatası: {e}")

    async def decide(self, system: str, user: str, actions: list[str], on_token=None):
        """LLM'den karar al. Dönen: dict(action, thought, latency, tokens, tps, raw)."""
        schema = {
            "type": "object",
            "properties": {
                "dusunce": {"type": "string"},
                "eylem": {"type": "string", "enum": actions},
            },
            "required": ["dusunce", "eylem"],
        }
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": True, "think": False, "format": schema,
            "keep_alive": KEEP_ALIVE, "options": OPTIONS,
        }
        s = await self.session()
        t0 = time.perf_counter()
        text, final = "", {}
        async with s.post(f"{OLLAMA_URL}/api/chat", json=body,
                          timeout=aiohttp.ClientTimeout(total=60)) as r:
            if r.status != 200:
                raise RuntimeError(f"Ollama HTTP {r.status}: {(await r.text())[:200]}")
            async for line in r.content:
                line = line.strip()
                if not line:
                    continue
                msg = json.loads(line)
                chunk = msg.get("message", {}).get("content", "")
                if chunk:
                    text += chunk
                    if on_token:
                        on_token(text)
                if msg.get("done"):
                    final = msg
        latency = time.perf_counter() - t0
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Kesik/bozuk JSON: eylem alanını metinden kurtarmayı dene
            m = re.search(r'"eylem"\s*:\s*"([A-Z]+)"', text)
            t = re.search(r'"dusunce"\s*:\s*"([^"]*)', text)
            if not m:
                raise
            data = {"eylem": m.group(1), "dusunce": t.group(1) if t else ""}
        action = data.get("eylem")
        if action not in actions:
            raise ValueError(f"geçersiz eylem: {action!r}")
        tokens = final.get("eval_count") or 0
        ed = (final.get("eval_duration") or 0) / 1e9
        return {
            "action": action,
            "thought": str(data.get("dusunce", "")).strip(),
            "latency": latency,
            "tokens": tokens,
            "tps": (tokens / ed) if ed > 0 else None,
            "raw": text,
        }

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
