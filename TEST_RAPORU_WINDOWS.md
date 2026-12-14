# Windows Test Raporu: Labirent Pilotu

**Test tarihi:** 14 Aralık 2026
**Test eden:** İlayda ([@ilaydarslan](https://github.com/ilaydarslan))
**Test edilen sürüm:** `cf77f5a` (simülasyon kodu `93752e9` ile aynı; ilk sürüm `f0d0108` de aynı testlerden geçti)

## Özet

Bu rapor, macOS'ta yapılan testleri ([TEST_SONUCLARI.md](TEST_SONUCLARI.md)) **Windows'ta** tamamlar. Orada kapsam dışı bırakılan **web arayüzü**, **`BASLAT.bat`** ve **LLM cevap işleme** burada test edildi. `tests/test_simulasyon.py` testleri Windows'ta da çalıştırıldı: **4/4 geçti** (125 s).

Simülasyon, arayüz ve klasik (Trémaux) algoritma sorunsuz çalıştı. Klasik moddaki karar sayıları README'deki tabloyla **birebir aynı** çıktı, yani sonuçlar başka bir bilgisayarda da tekrarlanabiliyor. Test edilen 11 labirentin hepsi çarpışmasız çözüldü. Yeni eklenen kayıttan oynatmalı demo modu da hem yerelde (`?demo`) hem canlı GitHub Pages adresinde çalışıyor.

LLM (qwen3.5:9b) modu bu bilgisayarda **gerçek modelle denenemedi**: Ollama kurulu değil ve bilgisayarda NVIDIA ekran kartı yok. Bu durumda uygulama çökmedi, klasik algoritmaya geçti ve arayüzde bunu açıkça söyledi. LLM cevaplarını işleyen kod sahte bir Ollama sunucusuyla ayrıca test edildi.

Bulunan tek gerçek sorun `BASLAT.bat` ile ilgili (aşağıda 1. madde).

## Test ortamı

| | |
|---|---|
| İşletim sistemi | Windows 11 Home |
| İşlemci | Intel Core i7-1165G7 (4 çekirdek, 2,8 GHz) |
| Ekran kartı | Intel Iris Xe (tümleşik, NVIDIA yok) |
| Bellek | 16 GB |
| Python | 3.14.4 (3.13 kurulu değil) |
| Paketler | mujoco 4.1.0 · numpy 2.5.5 · aiohttp 3.14.5 (`requirements.txt` ile aynı) |
| Ollama | Kurulu değil |

## Yapılan testler

Testlerin tamamı `tests/headless_test.py` betiğiyle tekrarlanabilir:

```
.venv\Scripts\python.exe -m tests.headless_test
```

### 1. Labirent üretimi

5×5, 6×6, 7×7 ve 8×8 boyutlarında 1–100 arası tohumlarla (toplam 400 labirent) kontrol edildi. Hepsinde her hücreye ulaşılabiliyor, çıkış açık ve hesaplanan en kısa yol doğru. **Sorunlu labirent: yok.**

### 2. Klasik (Trémaux) modda tam uçuş

Fizik simülasyonu arayüz olmadan, olabildiğince hızlı koşturuldu. İlk dört satır README'deki tablonun klasik satırlarıdır.

| Labirent | Tohum | Sonuç | Karar | README'deki karar | En kısa yol | Çarpışma | Simülasyon süresi |
|---|---|---|---|---|---|---|---|
| 6×6 | 2 | Çıkış bulundu | 39 | 39 ✅ | 11 | 0 | 117,2 s |
| 6×6 | 5 | Çıkış bulundu | 57 | 57 ✅ | 17 | 0 | 179,3 s |
| 6×6 | 42 | Çıkış bulundu | 33 | 33 ✅ | 13 | 0 | 106,5 s |
| 7×7 | 73895 | Çıkış bulundu | 41 | 41 ✅ | 17 | 0 | 130,5 s |
| 6×6 | 7 | Çıkış bulundu | 32 | – | 12 | 0 | 98,1 s |
| 6×6 | 100 | Çıkış bulundu | 41 | – | 13 | 0 | 133,8 s |
| 6×6 | 2024 | Çıkış bulundu | 22 | – | 16 | 0 | 73,3 s |
| 6×6 | 31337 | Çıkış bulundu | 20 | – | 16 | 0 | 65,0 s |
| 8×8 | 11 | Çıkış bulundu | 63 | – | 43 | 0 | 195,4 s |
| 8×8 | 999 | Çıkış bulundu | 38 | – | 32 | 0 | 122,7 s |

**Performans:** Fizik bu dizüstü bilgisayarda gerçek zamandan yaklaşık **11–15 kat hızlı** çalıştı (iki ayrı çalıştırma). Yani uygulama güçlü bir ekran kartı olmadan da klasik modda akıcı çalışabiliyor.

### 3. Ollama yokken uygulamanın davranışı

LLM istemcisi çökmeden `hata` durumuna geçti ve şu mesajı verdi: *"Ollama bulunamadı. ollama.com adresinden kurun."* Arayüzde de "Klasik algoritma kullanılacak" uyarısı göründü. ✅

### 4. LLM cevap ayrıştırma (sahte Ollama sunucusu)

Ollama'nın akış (stream) biçimini taklit eden küçük bir sunucuyla üç durum denendi:

| Durum | Modelin cevabı | Sonuç |
|---|---|---|
| Geçerli | `{"dusunce": "...", "eylem": "SAG"}` | `SAG` seçildi ✅ |
| Kesik JSON | `{"dusunce": "...", "eylem": "SOL"` (kapanış yok) | Metinden kurtarıldı, `SOL` seçildi ✅ |
| İzin verilmeyen eylem | `"eylem": "GERI"` (seçeneklerde yok) | `ValueError` verdi, bu durumda klasik algoritma devralır ✅ |

Modele gönderilen JSON şemasında yalnızca o an geçerli eylemler vardı. ✅

### 5. Arayüz (tarayıcıda elle)

Sunucu `python -m app.server` ile başlatıldı ve arayüz tarayıcıda açıldı.

- Sayfa yüklendi; üst barda LLM durumu ve "Ollama bulunamadı" uyarısı doğru göründü. ✅
- **Drone'u Bırak** ile 6×6 labirent (tohum 490422) 4× hızda çözüldü: 96,6 s, 30 karar, 29/36 hücre ziyaret, 71,8 m mesafe, **0 çarpışma**, rota verimi %87. "Çıkış bulundu" penceresi açıldı. ✅
- **Yeni labirent**, **8×8** boyut seçimi, **3** tuşu (üstten kamera) ve **Boşluk** tuşu (drone'u bırak) çalıştı. ✅
- Tarayıcı konsolunda ve sunucu çıktısında hiç hata yok. ✅

### 6. Kayıttan oynatmalı demo modu (`93752e9` ile gelen)

- Yerelde `http://127.0.0.1:8765/?demo` açıldı: üst barda "Demo kaydı" ve "Canlı demo…" notu göründü. ✅
- 6×6 tohum 2 LLM kaydı oynatıldı: **11 karar, 11'i de qwen3.5:9b**, ortalama LLM süresi 0,78 s, 11/36 hücre, 26,2 m, **0 çarpışma**, rota verimi %100. README'deki LLM satırıyla aynı. ✅
- Klasik kayıtlar bu bilgisayardaki ölçümlerle tutarlı: 6×6/2 → 39, 6×6/5 → 57, 8×8/11 → 63 karar (yukarıdaki tabloyla aynı). ✅
- Canlı demo (https://ahmedberatai.github.io/drone-labirent/) açılıyor; sayfa, `demo.js`, `demo/index.json` ve kayıt dosyaları 200 dönüyor, sayfa demo modunda başlıyor. ✅

## Bulunan sorunlar ve öneriler

### 1. `BASLAT.bat`, Python 3.13 yoksa çalışmıyor (önemli)

`uv` kurulu değilse betik `py -3.13 -m venv .venv` çalıştırıyor. Bu bilgisayarda yalnızca Python 3.14 var ve komut şu hatayı veriyor:

```
[ERROR] No runtime installed that matches 3.13. Try running "py install 3.13".
```

Sanal ortam oluşmadığı için paketler kurulmuyor ve sunucu açılmıyor. Ardından betik *"8765 portu başka bir program tarafından kullanılıyor olabilir"* diyor; bu mesaj yanıltıcı, çünkü asıl sorun Python sürümü.

Proje Python 3.14 ile sorunsuz çalıştı (yukarıdaki testlerin hepsi 3.14 ile yapıldı). Öneriler:

- Önce `py -3.13` denensin, o yoksa `py -3` ile yüklü olan sürüm kullanılsın (ya da sürüm hiç sabitlenmesin).
- Sanal ortam oluşturulamazsa betik bunu ayrıca söyleyip dursun; port mesajı yalnızca sunucu gerçekten açılamadığında çıksın.

Bu sorun `BASLAT.bat` okunarak ve `py -3.13` komutunun bu bilgisayarda hata verdiği doğrulanarak bulundu; `BASLAT.bat` uçtan uca çalıştırılmadı.

### 2. Çok uzun klasör yollarında MuJoCo açılmıyor (küçük, Windows kaynaklı)

Proje çok derin bir klasöre konduğunda (`.venv` yolu 260 karakteri aşınca) MuJoCo şu hatayı veriyor:

```
ImportError: DLL load failed while importing _specs: The filename or extension is too long.
```

Bu Windows'un yol uzunluğu sınırından kaynaklanıyor. Projeyi `C:\projeler\drone-labirent` gibi kısa bir yola koymak sorunu çözüyor. README'nin "Sorun giderme" bölümüne bir satır eklenebilir.

### 3. README ile demo kaydı arasında küçük fark (bilgi)

[TEST_SONUCLARI.md](TEST_SONUCLARI.md)'de de belirtildiği gibi, README'deki tabloda 6×6 tohum 5 için LLM **33 karar** yazıyor, demo kaydında ise **37 karar**. Model `temperature: 0.2` ile çalıştığı için bu fark normal. README'ye "LLM sonuçları çalıştırmadan çalıştırmaya biraz değişebilir" notu eklenebilir.

### 4. LLM modu gerçek modelle test edilmedi

Bu bilgisayarda Ollama ve NVIDIA ekran kartı olmadığı için README'deki LLM satırları (ör. 6×6 tohum 2'de 11 karar) tekrarlanamadı. Bu kısım ekran kartı olan bir bilgisayarda ayrıca test edilmeli.
