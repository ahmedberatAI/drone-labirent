# Labirent Pilotu: LLM ile Otonom Drone

Fizik tabanlı bir simülasyonda dört pervaneli bir drone, haritasını bilmediği bir labirentte çıkışı kendi başına bulur. Her kavşakta ne yapacağına, bilgisayarda yerel olarak çalışan bir dil modeli (**qwen3.5:9b**) karar verir.

**Canlı demo:** https://ahmedberatai.github.io/drone-labirent/

> Canlı demo statiktir: GitHub Pages'de Python, MuJoCo ve dil modeli çalışamaz. Bu yüzden görevler bilgisayarda gerçek fizik ve gerçek qwen3.5:9b ile bir kez çalıştırılıp kaydedildi (`web/demo/`), sayfa bu kayıtları aynı zamanlamayla oynatır. Gerçek zamanlı sürüm için aşağıdaki adımlarla yerelde çalıştırın.

## Çalıştırma

**Gereken:** Windows 10/11 ve Python 3.12, 3.13 ya da 3.14. `BASLAT.bat` uygun sürümü kendisi bulur (`uv` kuruluysa onu kullanır). LLM modu için Ollama ve `qwen3.5:9b` modeli gerekir; yoksa uygulama klasik algoritmayla çalışır.

1. **`BASLAT.bat`** dosyasına çift tıklayın.
2. Tarayıcı kendiliğinden açılır (`http://127.0.0.1:8765`). Model GPU'ya birkaç saniyede yüklenir; üst bardaki **LLM** göstergesi yeşile döner.
3. **Drone'u Bırak** düğmesine (veya **Boşluk** tuşuna) basın.

Sunumdan önce tarayıcıyı **F11** ile tam ekran yapın. Ekran 1920×1080 çözünürlüğe göre tasarlandı.

| Tuş | İşlev |
|---|---|
| Boşluk | Drone'u bırak / duraklat |
| N | Yeni labirent |
| R | Aynı labirenti baştan başlat |
| 1 – 4 | Kamera: Genel · Takip · Üstten · Sinematik |
| H | "Nasıl çalışır?" penceresi |

## Arayüz

Arayüz Apple'ın tasarım dilini izler: açık zemin (#f5f5f7), beyaz kartlar, tek vurgu rengi (Apple mavisi #0071e3), Inter yazı tipi ve macOS profesyonel uygulamalarındaki gibi kenar çubuğu + orta alan + denetçi düzeni.

- **Sol:** görev ayarları, uçuş telemetrisi (irtifa, hız, yön, yapay ufuk, motor itkileri) ve lidar radarı.
- **Orta:** beyaz maket görünümünde 3D sahne. Rota mavi bir çizgiyle, ziyaret edilen hücreler açık maviyle gösterilir. Sol üstte o anki aşama (Algıla · Düşün · Dön · İlerle), sağ üstte drone'un kendi çizdiği harita yer alır.
- **Sağ:** her adımda modelin kararı, gerekçesi, dört yönün durumu ve karar geçmişi.
- **Alt:** süre, karar sayısı, LLM kararı, ortalama LLM süresi, ziyaret edilen hücre, mesafe, çarpışma.

1920×1080 ve 1366×768 çözünürlüklerde test edildi.

## Sistem nasıl çalışıyor?

```
MuJoCo fizik dünyası (500 Hz)
   │  labirent duvarları + 1,2 kg kuadkopter (4 ayrı motor itkisi)
   ▼
Lidar (90 ışın, 360°, 8 m, gürültülü)
   ▼
Hafıza / harita  ── drone kendi haritasını çıkarır: açık yönler, ziyaret sayıları,
   │                 her geçitten kaç kez geçildiği (Trémaux işaretleri)
   ▼
Durum metni (prompt) → qwen3.5:9b (Ollama, yerel GPU)
   │  cevap JSON şemasıyla kısıtlı: {"dusunce": "...", "eylem": "ILERI|SAG|SOL|GERI"}
   ▼
Min-sarsıntı (min-jerk) yörünge planlayıcı → SE(3) geometrik uçuş kontrolcüsü → 4 motor
```

Döngü her hücrede tekrarlanır: **Algıla → Düşün → Dön → İlerle**.

### LLM'in rolü
- Drone labirentin haritasını **bilmez**. LLM'e yalnızca o anki lidar ölçümleri ve drone'un kendi hafızası gönderilir.
- Model önce tek cümlelik bir gerekçe yazar, sonra yönü seçer. Bu gerekçe arayüzde canlı olarak akar.
- JSON şeması yalnızca o an fiziksel olarak açık olan yönlere izin verir. Bu yüzden model duvara doğru bir komut veremez.
- Tek bir yol varsa model çağrılmaz ("Otomatik"). Model hata verirse klasik algoritma o adımı devralır ("Yedek").

### Güvenilirlik
- **Trémaux hafızası:** iki kez geçilen geçit kapanır, böylece drone sonsuz döngüye giremez.
- **Klasik mod:** aynı labirent LLM olmadan, saf algoritmayla çözdürülüp karşılaştırılabilir.
- **Gerçek fizik:** drone motor itkileriyle uçar, eğim ve hız sınırları vardır, duvara temas çarpışma olarak sayılır.

## Test sonuçları (bu bilgisayarda)

| Labirent | Karar verici | Karar sayısı | En kısa yol | Çarpışma |
|---|---|---|---|---|
| 6×6, kod 2 | qwen3.5:9b | **11** | 11 | 0 |
| 6×6, kod 2 | Klasik (Trémaux) | 39 | 11 | 0 |
| 6×6, kod 5 | qwen3.5:9b | **33** | 17 | 0 |
| 6×6, kod 5 | Klasik (Trémaux) | 57 | 17 | 0 |
| 6×6, kod 42 | qwen3.5:9b | 23 | 13 | 0 |
| 6×6, kod 42 | Klasik (Trémaux) | 33 | 13 | 0 |
| 7×7, kod 73895 | qwen3.5:9b | 49 | 17 | 0 |
| 7×7, kod 73895 | Klasik (Trémaux) | **41** | 17 | 0 |

**LLM sonuçları çalıştırmadan çalıştırmaya biraz değişir.** Model `temperature: 0.2` ile çalıştığı için aynı labirentte farklı bir yol seçebilir: örneğin 6×6 kod 5, yukarıdaki çalıştırmada 33 kararla, canlı demodaki kayıtta 37 kararla çözüldü. Klasik algoritma ise deterministiktir; karar sayıları her bilgisayarda birebir aynı çıkar (bkz. [Testler](#testler)).

LLM her labirentte daha iyi değil: 7×7 örnekte klasik algoritma daha az kararla çıktı. Sunumda bu dürüst bir tartışma noktası olur, çünkü LLM "kısa yol sezgisi" kullanırken bazen yanlış tarafa sapıyor. Klasik algoritma 8 farklı labirentin 8'ini de çarpışmasız çözdü. LLM kararları ortalama **0,8–1,0 saniye** sürüyor (RTX 5090, model GPU'da 5,5 GB yer kaplıyor).

## Testler

Testler Ollama gerektirmez; labirent üretimini ve klasik modda gerçek fizikli uçuşları baştan sona çalıştırır.

```
.venv\Scripts\python.exe -m unittest tests.test_simulasyon -v   # 4 test
.venv\Scripts\python.exe -m tests.headless_test                 # uçuşlar + LLM istemcisi
```

| Rapor | Ortam | Sonuç |
|---|---|---|
| [TEST_SONUCLARI.md](TEST_SONUCLARI.md) (Beyza Seray Seyrek) | macOS, Python 3.13 | 4/4 test, 7 labirentin 7'si çarpışmasız |
| [TEST_RAPORU_WINDOWS.md](TEST_RAPORU_WINDOWS.md) (İlayda) | Windows 11, Python 3.14, GPU yok | 11 labirentin 11'i çarpışmasız, arayüz ve demo elle test edildi |

Raporlarda bulunan sorunlar giderildi: `BASLAT.bat` artık Python 3.13 yoksa 3.14 ya da 3.12'yi kullanıyor, her hatayı ayrı ve doğru bir mesajla bildiriyor; uzun klasör yolu sorunu aşağıda **Sorun giderme** bölümünde.

## Sunumda ne anlatılabilir?

1. **"Bıraktığımız anda yol buluyor":** Drone'u Bırak'a basın; drone kalkar, tarar ve ilk kararını verir.
2. **Sağ panel:** LLM'e giden mesajı ("Modele giden mesaj") ve modelin ham JSON cevabını açıp gösterin. Pusuladaki dört yön, modelin o an neleri gördüğünü özetler.
3. **Mini harita:** Drone'un zihnindeki harita lidar noktalarıyla adım adım çizilir. "Gerçeği göster" ile gerçek labirentle karşılaştırın.
4. **Keşif görünümü:** Soluk duvarlar, drone'un henüz görmediği yerlerdir. Lidar bir duvara çarptığı anda o duvar belirginleşir.
5. **Karşılaştırma:** Aynı labirenti **Klasik algoritma** ile çözdürün (Tekrar düğmesi aynı labirenti yeniden açar) ve karar sayılarını kıyaslayın.

## Dosyalar

| Dosya | İçerik |
|---|---|
| `app/maze.py` | Labirent üretimi (geri izleme + döngüler, çıkış uzak bir kenarda) |
| `app/physics.py` | MuJoCo modeli, kuadkopter, SE(3) kontrolcü, lidar |
| `app/mission.py` | Görev döngüsü, drone hafızası, prompt, Trémaux algoritması |
| `app/llm.py` | Ollama bağlantısı: otomatik başlatma, ön yükleme, akışlı karar |
| `app/server.py` | Web sunucusu, gerçek zamanlı simülasyon, WebSocket yayını |
| `app/record_demo.py` | Canlı demo için görevleri gerçek LLM ile çalıştırıp `web/demo/` altına kaydeder |
| `web/demo.js` | Sunucu yokken kayıtları oynatan demo oynatıcı (GitHub Pages) |
| `web/` | Arayüz: Three.js 3D sahne, radar, harita, LLM paneli (internetsiz çalışır) |

## Canlı demoyu güncelleme

```
.venv\Scripts\python.exe -m app.record_demo      # kayıtları yeniden üretir (Ollama gerekir)
git subtree split --prefix web -b gh-pages       # web/ klasöründen Pages dalı
git push -f origin gh-pages
```

Yerelde demo modunu denemek için sunucu açıkken adrese `?demo` ekleyin: `http://127.0.0.1:8765/?demo`

## Sorun giderme

- **LLM göstergesi kırmızı:** Ollama bulunamadı ya da model eksik. Uygulama yine çalışır ama kararları klasik algoritma verir. Modeli kurmak için: `ollama pull qwen3.5:9b`
- **"Uygun Python bulunamadı":** python.org adresinden Python 3.13 kurun (kurulumda "Add python.exe to PATH" kutusunu işaretleyin) ve `BASLAT.bat`'ı tekrar çalıştırın.
- **"MuJoCo yüklenemedi" / `DLL load failed ... The filename or extension is too long`:** Klasör yolu Windows'un 260 karakter sınırını aşıyor. Projeyi `C:\projeler\drone-labirent` gibi kısa bir klasöre taşıyın.
- **"8765 portunu başka bir program kullanıyor":** O programı kapatın ya da başka bir port seçin: `.venv\Scripts\python.exe -m app.server --port 8766`. Labirent Pilotu zaten açıksa `BASLAT.bat` yeni bir kopya açmak yerine mevcut pencereyi tarayıcıda açar.
- **İlk karar yavaş:** Model ilk açılışta GPU'ya yüklenir (5–60 sn). Üst bardaki gösterge yeşil olmadan başlatmayın.
