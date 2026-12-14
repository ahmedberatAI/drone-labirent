# Test Sonuçları

**Tarih:** 14 Aralık 2026
**Ortam:** macOS (Darwin 24.5), Python 3.13.9, mujoco 4.1.0, numpy 2.5.5, aiohttp 3.14.5
**Komut:** `python -m unittest tests.test_simulasyon -v`

Testler Ollama / LLM gerektirmez. Labirent üretimi doğrulanır, ardından drone klasik (Trémaux) modda gerçek MuJoCo fiziğiyle, sunucunun kullandığı adım döngüsüyle baştan sona uçurulur.

## Özet

```
test_classic_mode_solves_mazes ... ok
test_deterministic ............... ok
test_single_exit_on_border ....... ok
test_walls_consistent_and_connected ok

Ran 4 tests in 28.0s — OK
```

## Labirent testleri

| Test | Kontrol | Sonuç |
|---|---|---|
| `test_deterministic` | Aynı tohum aynı labirenti ve çıkışı üretiyor | ✅ |
| `test_walls_consistent_and_connected` | 4×4–8×8, 29'ar tohum (145 labirent): komşu duvarlar tutarlı, tüm hücrelere ulaşılabiliyor | ✅ |
| `test_single_exit_on_border` | Tek çıkış var, kenarda; `shortest_path_len` BFS ile uyuşuyor | ✅ |

## Uçuş testleri (klasik mod, gerçek fizik)

| Labirent | Sonuç | Karar | En kısa yol | Ziyaret edilen hücre | Simülasyon süresi | Mesafe | Çarpışma | Yedek |
|---|---|---|---|---|---|---|---|---|
| 6×6, kod 2 | ✅ çıktı | 39 | 11 | 32 / 36 | 117,1 s | 93,1 m | 0 | 0 |
| 6×6, kod 5 | ✅ çıktı | 57 | 17 | 35 / 36 | 179,3 s | 136,6 m | 0 | 0 |
| 6×6, kod 42 | ✅ çıktı | 33 | 13 | 23 / 36 | 106,4 s | 79,0 m | 0 | 0 |
| 7×7, kod 73895 | ✅ çıktı | 41 | 17 | 33 / 49 | 130,4 s | 98,2 m | 0 | 0 |
| 5×5, kod 7 | ✅ çıktı | 27 | 19 | 24 / 25 | 90,1 s | 64,7 m | 0 | 0 |
| 7×7, kod 21 | ✅ çıktı | 23 | 15 | 22 / 49 | 74,6 s | 55,0 m | 0 | 0 |
| 8×8, kod 11 | ✅ çıktı | 63 | 43 | 54 / 64 | 195,3 s | 150,9 m | 0 | 0 |

**7 labirentin 7'si çarpışmasız çözüldü.**

## Tekrarlanabilirlik

- README'deki klasik mod sonuçları (6×6 kod 2/5/42, 7×7 kod 73895: 39 / 57 / 33 / 41 karar, 0 çarpışma) **birebir** tekrarlandı.
- `web/demo/index.json` içindeki 5 klasik kayıt (karar sayısı ve süre) **birebir** tekrarlandı. Simülasyon deterministik.

## Kapsam dışı

- **LLM modu (qwen3.5:9b):** Bu makinede Ollama/GPU yok, test edilmedi. LLM sonuçları zaten deterministik değildir; örneğin 6×6 kod 5 README'de 33 karar, demo kaydında 37 karar.
- **Web arayüzü (`web/*.js`):** Tarayıcıda elle test edilmedi.
- `BASLAT.bat` Windows'a özgü olduğu için çalıştırılmadı; kurulum `requirements.txt` ile elle yapıldı.
