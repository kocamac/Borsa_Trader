# Borsa Trader

BIST (Borsa İstanbul) ve ABD hisseleri için çok ajanlı bir analiz sistemi. [TradingAgents](https://github.com/TauricResearch/TradingAgents)
(analist, boğa/ayı tartışması, trader, risk ekibi) ile yerel bir [Borsa MCP](https://github.com/saidsurucu/borsa-mcp)
sunucusunu (İş Yatırım, KAP, TCMB EVDS verileri) birleştirir; Türkçe bir web arayüzü, skor kartı ve karar takibi ekler.
Çıktı bir rapordur: **"al/sat" demez**, gerekçeli bir değerlendirme ve puan bandı verir.

> **Uyarı:** Bu yazılım yatırım tavsiyesi değildir. Kişisel kullanım içindir. Üretilen raporlar hata içerebilir;
> hiçbir karar yalnız bu çıktıya dayandırılmamalıdır. Veri kaynaklarının (İş Yatırım, Yahoo Finance, TradingView,
> TCMB EVDS, FRED, SEC EDGAR) kullanım koşulları kullanıcının sorumluluğundadır; kaynaklara gereksiz yük bindirmeyin
> (aynı hisseyi arka arkaya yenilemeyin, önbelleği kullanın).

## Gereksinimler

- Docker Desktop (Windows / Mac) ya da Docker Engine + Compose eklentisi (Linux); Compose **2.24 veya üstü**.
- Bir Anthropic API anahtarı (gerçek analiz için). İsteğe bağlı: FRED ve TCMB EVDS anahtarları (ikisi de ücretsiz).
- İlk kurulumda imajlar derlenir (birkaç dakika, internet gerekir).

## Kurulum (üç adım)

**Windows (PowerShell):**

```powershell
git clone https://github.com/kocamac/Borsa_Trader.git Borsa_Trader
cd Borsa_Trader
Copy-Item .env.example .env      # .env dosyasını açıp anahtarlarını yazın
docker compose up -d
```

**Mac / Linux:**

```sh
git clone https://github.com/kocamac/Borsa_Trader.git Borsa_Trader && cd Borsa_Trader
cp .env.example .env             # .env dosyasını açıp anahtarlarını yazın
docker compose up -d
```

Arayüz: <http://127.0.0.1:8080>. `docker compose up -d` yalnız **borsa-mcp** ve **web** servislerini kaldırır;
analiz konteyneri (`tradingagents`) her koşuda ayrıca açılıp kapanır.

Anahtarların yazıldığı **tek yer kök `.env` dosyasıdır**; alt klasörlerde `.env` kullanılmaz. `.env` dosyası yoksa
servisler yine de açılır, ancak arayüzün "Sistem" sayfası eksik anahtarı gösterir ve analiz başlamaz. Anahtarı
yazdıktan sonra `docker compose up -d` komutunu yeniden çalıştırın (değişen ortam yeniden okunur).

## Kullanım

- **Arayüz:** hisse arayın (BIST ya da ABD), seçenekleri belirleyin, analizi başlatın; biten rapor arşivde açılır,
  "Takip" sayfası geçmiş kararların sonradan nasıl sonuç verdiğini gösterir.
- **Komut satırı:**
  - Windows: `.\analiz.ps1 KCHOL` · `.\analiz.ps1 NVDA -US` · `-Tam` (sentiment dahil) · `-Ekonomik` (haiku, daha ucuz) ·
    `-Yenile` (önbelleği yok say) · `-Borsasiz` (Borsa MCP'siz, Yahoo zinciri)
  - Mac / Linux: `./analiz.sh KCHOL` · `./analiz.sh NVDA --us` · `--tam` · `--ekonomik` · `--yenile` · `--borsasiz`
    (PowerShell tarzı `-US`, `-Tam` yazımları da kabul edilir)
- Raporlar, önbellek ve veritabanı `./data` klasöründe tutulur (depoya girmez).

### Süre ve maliyet

Bir koşu yaklaşık **7-9 dakika** sürer ve yaklaşık **200-250 bin token** harcar; claude-sonnet-5 liste fiyatıyla
bu **≈ 0,85 $** eder. `-Ekonomik` daha ucuzdur, kalite biraz düşer. Soğuk önbellekte İş Yatırım mali tabloları
birkaç dakika sürebilir; ikinci koşuda önbellekten gelir.


### Toplu koşu

Birden çok hisseyi sırayla, gözetimsiz analiz etmek için: `.\toplu.ps1 -Hisseler ASTOR,FROTO,AEFES` (ya da
`-Dosya liste.txt`; `-US`, `-Ad`, `-Bekle` (varsayılan 30 sn), `-AzamiHata` (art arda hata sınırı, varsayılan 3),
`-YenidenDene`, `-Kuru` = yalnız plan). Her hisse için `analiz.ps1 -NoOpen` çağrılır; durum `data\toplu\<Ad>\durum.json`
ve `toplu.log` dosyalarına, kısa tablo `ozet.md` dosyasına yazılır. Aynı `-Ad` ile yeniden çalıştırınca biten hisseler
atlanır; bugün tamamlanmış (skor kartı olan) raporu bulunan hisse yeniden koşulmaz. **Süre ve maliyet:** hisse başına
≈ 7-9 dk ve ≈ 0,85 $; 15 hisse ≈ 2 saat ve ≈ 13 $. Koşular sıralıdır, paralel değildir. Mac / Linux karşılığı
`./toplu.sh --hisseler ASTOR,FROTO` (**denenmedi**, yalnız `bash -n` ile sözdizimi doğrulandı).
Testler: `powershell -NoProfile -ExecutionPolicy Bypass -File tests\toplu.test.ps1` (sahte docker; LLM çağrısı yok).

## Güncelleme

```sh
git pull
docker compose up -d --build
```

## Bilinen kısıtlar

- Sentiment (StockTwits/Reddit) BIST için boş rapor üretir; yalnız `-Tam` / `--tam` ile eklenir.
- Mali tablolar İş Yatırım'dan gelir. Kaynak hata verirse ya da ilk tabloyu 75 sn içinde vermezse (sağlıklı ama yavaş çekim kesilmez; zincirin toplam bütçesi 200 sn, istemci 240 sn bekler) bilanço ve gelir
  tablosu **Mynet Finans**'tan (ikinci kaynak), Mynet de olmazsa Yahoo'dan gelir; nakit akışının Mynet'te karşılığı yoktur,
  doğrudan Yahoo'ya düşer. Rapor "Veri kapsamı" tablosunda ve "Kontrol edilecekler" kutusunda her tablonun kaynağını yazar;
  ikinci kaynaktan ya da Yahoo'dan gelen tablo skor kartında veri güvenini en çok "Orta"ya indirir. Bu tablolar 7 gün değil
  24 saat saklanır (ertesi gün İş Yatırım yeniden denenir). Bankalar için Mynet kullanılmaz (sayfa biçimi ve konsolidasyon
  tabanı İş Yatırım'la tutmadı). Yahoo nakit akışı çeyreklik değerdir; İş Yatırım ve Mynet tabloları yılbaşından kümülatiftir.
  Eski (bayat) tablolar kullanılmaz.
- Borsa MCP sağlıksızsa analiz Yahoo zinciriyle sürer; kalite ve kapsam düşer.
- Web arayüzü varsayılan olarak yalnız `127.0.0.1` adresinde dinler. Ağa açmak için `.env` içinde `WEB_BIND=0.0.0.0` ve
  `WEB_PASSWORD` birlikte verilmelidir (parolasız servis açılmaz). Arayüz tek kullanıcılıdır; internete doğrudan açmayın.
- Linux'ta `./data` klasörünü Docker kök sahipliğiyle oluşturursa konteynerdeki kullanıcı yazamayabilir; sorun
  yaşarsanız önce `mkdir -p data && chmod 777 data` çalıştırın (bu yol Linux'ta denenmedi).

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `docker compose up -d` `env file ... not found` diyor | Compose sürümünüz eski (2.24 altı); Docker'ı güncelleyin. |
| Arayüz açılıyor, analiz başlamıyor | `.env` içinde `ANTHROPIC_API_KEY` boş; yazıp `docker compose up -d` çalıştırın. |
| `127.0.0.1:8080` meşgul | `docker-compose.yml` içindeki `8080:8080` portunu değiştirin. |
| borsa-mcp "unhealthy" | `docker compose logs borsa-mcp`; analiz yine de Yahoo zinciriyle çalışır (`-Borsasiz`). |
| Anahtar değişikliği görünmüyor | `docker compose up -d` komutunu yeniden çalıştırın. |
| Tamamen temizlemek | `docker compose down` (veriyi silmez); `./data` klasörünü elle silmeden raporlar korunur. |

## Lisans

Kendi yazdığımız bölümler MIT (bkz. `LICENSE`); `TradingAgents/` (Apache-2.0) ve `borsa-mcp/` (MIT) kendi
lisanslarına tabidir. Ayrıntı ve değişiklik bildirimi: `UPSTREAM.md`.
