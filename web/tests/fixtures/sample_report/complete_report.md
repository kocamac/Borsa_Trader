# Trading Analysis Report: KCHOL.IS

- Analysis date: 2026-12-09
- Rating: Hold
- Generated: 2026-12-09 10:57:51
- TradingAgents 0.7.1: anthropic, deep claude-sonnet-5, quick claude-sonnet-5
- Analysts: market, news, fundamentals; research debate rounds 1, risk debate rounds 1
- Data vendors: core_stock_apis borsa_mcp,yfinance, technical_indicators yfinance, fundamental_data borsa_mcp,sec_edgar,yfinance, news_data borsa_mcp,yfinance, macro_data borsa_mcp,fred, prediction_markets polymarket

## Kontrol edilecekler

Otomatik kontrollerde işaretlenen madde yok.

## Veri kapsamı

| Veri kalemi | Kaynak | Durum |
|---|---|---|
| Fiyat verisi (OHLCV) | Borsa MCP (borsapy) | geldi |
| Teknik göstergeler | Yahoo | geldi |
| Şirket profili ve oranlar | Borsa MCP (yfinance, isyatirim, önbellek 2026-12-09) | geldi |
| Bilanço | Borsa MCP (isyatirim, önbellek 2026-12-09) | geldi |
| Gelir tablosu | Borsa MCP (isyatirim, önbellek 2026-12-09) | geldi |
| Nakit akışı | Borsa MCP (isyatirim, önbellek 2026-12-09) | geldi |
| Şirket haberleri | Borsa MCP (mynet, önbellek 2026-12-09) + Yahoo | geldi |
| Genel piyasa haberleri | Yahoo | geldi |
| İçeriden işlemler | Yahoo | geldi |
| Makro göstergeler | Borsa MCP (borsapy) → Borsa MCP (tcmb) | geldi (kısmen) |
| Tahmin piyasaları | Polymarket | geldi |

## I. Analyst Team Reports

### Market Analyst
# KCHOL.IS (Koç Holding A.Ş.) – Teknik Analiz Raporu
**Tarih: 2026-12-09**

## Genel Görünüm

KCHOL.IS, Kasım ayı başında gördüğü yerel zirveden (2026-11-09 civarı 212.40 TL kapanış) bu yana belirgin bir düzeltme sürecinde. Doğrulanmış en son kapanış **181.70 TL** (2026-12-09), bir önceki güne göre (181.80 TL) hafif düşüş göstermiş ve hisse son 30 işlem gününün dip bölgesinde seyrediyor. Son iki ayın (Ekim-Kasım 2026) aylık mum verilerine bakıldığında da hisse Eylül sonunda 232.5 TL'ye kadar yükseldikten sonra kademeli bir gerileme içinde; Aralık ayı açılışı 191.3 TL'den başlayıp 181.7 TL'ye kadar sarkmış durumda.

## Trend Yapısı (Hareketli Ortalamalar)

- **close_10_ema (186.73)**: Kısa vadeli ortalama, fiyatın (181.70) altında kalmaya devam ediyor ve kendisi de hızla düşüyor (16 Kasım'da 205.17 iken bugün 186.73). Bu, kısa vadeli momentumun net negatif olduğunu gösteriyor.
- **close_50_sma (199.77)**: Orta vadeli ortalama da sürekli aşağı eğilimli (9 Kasım'da 210.91 idi). Fiyat, 50 SMA'nın yaklaşık 18 TL altında — orta vadeli trendin de bozulduğuna işaret ediyor.
- **close_200_sma (200.13)**: Uzun vadeli ortalama şu anda neredeyse yatay/çok hafif düşüşte (200.97 → 200.13). Önemli nokta: **50 SMA (199.77) ile 200 SMA (200.13) birbirine çok yakın** ve 50 SMA, 200 SMA'nın az altına inmiş durumda — bu, potansiyel bir "ölüm kesişimi" (death cross) oluşumuna işaret ediyor ve uzun vadeli trend sinyali açısından dikkatle izlenmeli. Fiyatın her iki ortalamanın da altında olması, hem orta hem uzun vadeli trendin baskı altında olduğunu teyit ediyor.

**Yorum**: Üç ortalama da fiyatın üzerinde ve kendileri de düşüş eğiliminde — bu, net bir aşağı yönlü trend yapısı (downtrend) sinyali. Kısa EMA'nın 50 ve 200 SMA'dan çok daha hızlı düşmesi, satış baskısının yeni ve güçlü olduğunu gösteriyor.

## Momentum (MACD & RSI)

- **MACD (-4.92)** ve **MACD Sinyal (-4.39)**: MACD çizgisi sinyal çizgisinin altında, histogram negatif ve genişlemeye devam ediyor (**macdh: -0.53**, 2026-12-01'de -4.35 iken bugün -4.92 MACD ile fark büyüyor). Bu, aşağı yönlü momentumun hâlâ güçlü olduğunu, henüz bir toparlanma/kesişim sinyali vermediğini gösteriyor. Ancak MACD'nin -5.07 (26 Kasım) seviyesinden -4.92'ye hafif toparlanma göstermesi, düşüş hızının bir miktar yavaşlamış olabileceğine dair erken bir ipucu - teyit gerektirir.
- **RSI (35.91)**: Aşırı satım bölgesine (30) yaklaşmış ama henüz girmemiş. Son 30 günde RSI, 9 Kasım'da 57.95'ten bugün 35.91'e kadar düzenli olarak gerilemiş. 25 Kasım'da 32.88 ile dip test edilmiş, ardından kısa süreli bir toparlanma (45.33, 1 Aralık) yaşanmış, fakat son üç günde tekrar 35'e geri dönülmüş. Bu, net bir aşırı satım sinyali olmasa da momentumun zayıf kaldığını ve RSI'nin 30 eşiğine yakın bir bölgede "yapışkan" kaldığını gösteriyor — güçlü düşüş trendlerinde RSI'nin aşırı satım bölgesinde uzun süre kalabileceği unutulmamalı.

## Volatilite (Bollinger Bantları & ATR)

- **Bollinger Orta Bant (boll): 191.73** — fiyat (181.70) bu bandın belirgin şekilde altında.
- **Bollinger Üst Bant (boll_ub): 207.72**, **Alt Bant (boll_lb): 175.73**. Fiyat, alt banda (175.73) sadece ~6 TL mesafede ve bant genişliği daralmaya devam ediyor (üst bant 215'ten 207.72'ye, alt bant ise görece sabit/daha yavaş hareket ediyor) — bu, fiyatın alt banda doğru "kaydığını" ve potansiyel bir aşırı satım/tepki bölgesine yaklaştığını gösteriyor. Ancak bantların daralması aynı zamanda trendin güçlü kalabileceğine de işaret edebilir; fiyatın alt bandı net kırması halinde daha derin bir düşüş riski var.
- **ATR (5.39)**: Oynaklık, Kasım ortasındaki 6.5-6.9 TL bandından bugün 5.39 TL'ye kademeli olarak gerilemiş. Bu, satış baskısının şiddetinin hafiflediğini (fiyat hareketlerinin daha az "sert" olduğunu) gösteriyor — trend devam etse de volatilite azalıyor. Stop-loss belirlerken güncel ATR (~5.4 TL), giriş fiyatının altında/üstünde 1-1.5x ATR (yaklaşık 5.5-8 TL) mesafe bırakmak makul bir risk yönetimi yaklaşımı olabilir.

## Sentez

Tüm göstergeler tutarlı bir şekilde **orta-kısa vadeli düşüş trendi** resmi çiziyor:
1. Fiyat, tüm büyük hareketli ortalamaların (10 EMA, 50 SMA, 200 SMA) altında.
2. 50 SMA ile 200 SMA birbirine çok yakınlaşmış — potansiyel ölüm kesişimi riski izlenmeli.
3. MACD negatif ve histogram genişlemeye devam ediyor — momentum hâlâ satıcı lehine.
4. RSI (35.91) aşırı satıma yakın ama henüz net bir dönüş sinyali vermiyor.
5. Fiyat Bollinger alt bandına yaklaşıyor — kısa vadeli teknik bir sıçrama (relief rally) ihtimali var, ancak bu henüz teyit edilmiş değil.
6. ATR'nin gerilemesi, satış baskısının şiddetinin azaldığını, fakat yönün hâlâ net biçimde aşağı olduğunu gösteriyor.

**Önemli not**: get_stock_data aracından gelen aylık özet veri ile get_verified_market_snapshot/get_indicators günlük verileri farklı zaman çözünürlüğünde (aylık vs günlük) olduğu için doğrudan karşılaştırılmamalı; kesin fiyat ve gösterge değerleri için yalnızca doğrulanmış günlük anlık görüntü (snapshot) kaynak olarak kullanılmıştır.

---

## Özet Tablo

| Gösterge | Güncel Değer (2026-12-09) | Trend/Sinyal | Yorum |
|---|---:|---|---|
| Kapanış Fiyatı | 181.70 TL | Düşüş | Son 30 günün dip bölgesinde, 9 Kasım zirvesi (212.40) sonrası ~%14,5 geri çekilme |
| close_10_ema | 186.73 | Düşüş (hızlı) | Fiyatın üzerinde, hızla geriliyor — kısa vadeli momentum negatif |
| close_50_sma | 199.77 | Düşüş | Fiyatın ~18 TL üzerinde, orta vadeli trend bozuk |
| close_200_sma | 200.13 | Hafif düşüş/yatay | 50 SMA'ya çok yakın — olası ölüm kesişimi riski |
| MACD / Sinyal | -4.92 / -4.39 | Negatif, ayrışıyor | Histogram (-0.53) genişliyor, satış momentumu sürüyor |
| RSI | 35.91 | Zayıf, aşırı satıma yakın | 30 eşiğine yakın ama net sinyal yok, trend teyidi gerekli |
| Bollinger Üst/Alt Bant | 207.72 / 175.73 | Alt banda yaklaşma | Fiyat orta bandın (191.73) belirgin altında, alt banda ~6 TL mesafede |
| ATR | 5.39 | Azalan oynaklık | Kasım ortasına göre (~6.5-6.9) gerilemiş, risk yönetiminde 1-1.5x ATR stop önerilir |

**Rating**: Bearish

FINAL TRANSACTION PROPOSAL: **HOLD**

### News Analyst
# KCHOL.IS (Koç Holding A.Ş.) — Haftalık Piyasa ve Makro Araştırma Raporu
**Tarih: 2026-12-09 | Kapsam: 2026-12-02 – 2026-12-09**

## 1. Şirket Özelinde Gelişmeler

**Güntner Group akvizisyonu (en önemli haber):** KAP'a 2026-12-07 tarihinde yapılan güncelleme bildirimine göre, Koç Holding'in bağlı ortaklığı PolluxRam GmbH, Alman soğutma/ısı değiştirici sistemleri üreticisi Güntner Group GmbH'nin %100'ünü (Koç Holding'in dolaylı payı %75) satın almak üzere anlaşma yaptı. İşlem değeri yaklaşık **€1,685 milyar** olarak açıklandı (IntelliNews kaynağı). İşlemin 2027'nin ilk yarısında tamamlanması bekleniyor; yönetim kurulu kararı 23/11/2026 tarihli, bağımsız üyelerin çoğunluk onayı mevcut.

- Güntner, veri merkezleri dahil endüstriyel tesisler için soğutma sistemleri üretiyor — bu alan, küresel AI/veri merkezi yatırım dalgasıyla doğrudan ilişkili ve yüksek büyüme potansiyeli taşıyan bir segment.
- Romanya'daki (Sibiu) iki fabrika üzerinden Koç Holding'in endüstriyel/sanayi ayağını Avrupa'da genişletiyor — holding için uluslararası çeşitlendirme ve döviz geliri artışı anlamına gelebilir.
- Büyüklük açısından (€1.685mlr) Koç Holding'in konsolide büyüklüğüne göre orta ölçekli ama stratejik önemi yüksek bir hamle; veri merkezi soğutma pazarı büyüme potansiyeli nedeniyle piyasa bunu olumlu karşılayabilir.
- Dikkat: İşlem koşullara bağlı (regülasyon onayları vb.) ve tamamlanma 2027 H1'e sarkıyor, bu nedenle kısa vadeli nakit akışı etkisi sınırlı, orta-uzun vadeli hikaye.

Ayrıca SPK tarafından "işlem yasağı nedeniyle pay duyurusu" genel bir toplu duyuru olarak listelendi, ancak şirkete özel detay çekilemedi — bu muhtemelen KCHOL'u doğrudan ilgilendirmiyor, genel piyasa duyurusu olabilir.

## 2. Türkiye Makro Görünümü

**Enflasyon (TÜFE):** Kasım 2026 verisi yıllık **%30,08** (önceki ay %29,77'den yukarı), aylık **%1,11**. Yıllık enflasyon Aralık 2025'teki %30,89 seviyesine göre sadece 0,81 puan geriledi — dezenflasyon süreci yavaşlıyor, hatta son ayda hafif yukarı dönüş var. Bu, TCMB'nin faiz indirim temposunu yavaşlatma ihtimalini artırıyor; holding şirketleri için finansman maliyetleri yüksek kalmaya devam edebilir.

**Döviz kuru:** USD/TRY, 2026-06-12'den bu yana **%10,28 değer kaybetti** (46,29 → 51,05), Aralık ayında günlük bazda istikrarlı/kontrollü bir zayıflama devam ediyor (50,84 → 51,05 arası, haftalık ~%0,4 artış). EUR/TRY ise son 3 ayda hafif geriledi (56,58 → 55,52, -%1,87), euro'nun dolara göre relatif zayıflığını yansıtıyor.
- KCHOL için bu önemli: Koç Holding'in döviz geliri olan iştirakleri (Tüpraş, Otokoç ihracatı, şimdi Güntner ile Avrupa varlığı) TL'nin kontrollü değer kaybından faydalanabilir; ancak TL bazlı borçlanma maliyeti ve enflasyon muhasebesi etkisi de izlenmeli.

**TCMB fonlama maliyeti (tr_funding_cost):** Veri sağlayıcıdan zaman aşımı nedeniyle bu seferlik çekilemedi — veri mevcut değil, tahmin yürütülmedi.

## 3. Küresel Makro ve Piyasa Ortamı

**Fed kararı öncesi:** Haberler "Pre-Fed Bump" ve Fed kararı beklentisiyle hisse senetlerinin yükseldiğini gösteriyor (8-9 Aralık). Polymarket verileri çarpıcı: **"2026'da hiç Fed faiz indirimi olmayacak mı?"** sorusuna **%99 Evet** fiyatlanıyor ($10,1 milyon hacim) — yani piyasa 2026 boyunca Fed'in faiz indirmeyeceğini neredeyse kesin olarak fiyatlıyor. Bu, güçlü ABD doları/küresel sıkı finansal koşullar senaryosunu destekliyor, gelişen piyasa (Türkiye dahil) varlıkları için risk iştahını sınırlayabilir.

Not: ABD'de FRED tabanlı fed_funds_rate, 10y_treasury ve vix verileri bu seferlik vendor timeout nedeniyle çekilemedi — veri mevcut değil, tahmin yürütülmedi.

**Küresel risk iştahı:** Nasdaq'ta toparlanma, Microsoft %4 yükseliş, IBM kuantum stratejisiyle %6-7 ralli — teknoloji/AI odaklı risk iştahı güçlü. Bu, veri merkezi/AI altyapısına yatırım temasını destekliyor ve dolaylı olarak Güntner akvizisyonunun stratejik zamanlamasını mantıklı kılıyor (veri merkezi soğutma talebi artışı).

**Resesyon riskleri (Polymarket):** ABD resesyon olasılığı yıl sonuna kadar sadece **%2** olarak fiyatlanıyor — düşük küresel resesyon riski, risk iştahını destekliyor.

**Türkiye'ye özgü jeopolitik/politik riskler (Polymarket):**
- Erdoğan'ın 2026 sonuna kadar görevden ayrılması: %0,7 (çok düşük)
- Erken cumhurbaşkanlığı seçimi: %2 (düşük)
- İsrail-Türkiye askeri çatışması: %2 (düşük)
- Yunanistan-Türkiye askeri çatışma: %2 (düşük)
- ABD'nin CAATSA yaptırımlarını kaldırması: %18 (düşük-orta, son haftada -1,0pp düşüş)

Genel tablo: Türkiye'ye özgü kuyruk riskleri (siyasi istikrarsızlık, bölgesel çatışma) piyasa tarafından düşük olasılıklı görülüyor — bu, KCHOL gibi büyük ölçekli, çeşitlendirilmiş holding hisseleri için makro-politik arka planın nispeten sakin olduğunu gösteriyor.

## 4. Değerlendirme ve Trading Açısından Çıkarımlar

- **Pozitif:** Güntner akvizisyonu, Koç Holding'in büyüyen veri merkezi/soğutma pazarına stratejik girişini ve Avrupa'daki endüstriyel ayağının genişlemesini gösteriyor — orta-uzun vadeli büyüme hikayesi güçleniyor. Küresel AI/teknoloji rallisi bu temayı destekliyor.
- **Nötr/Dikkat:** TL enflasyonunun dezenflasyon hızının yavaşlaması (Kasım'da yıllık enflasyonun yukarı dönmesi) TCMB'nin faiz indirim patikasını yavaşlatabilir, bu da TL bazlı finansman maliyetlerini yüksek tutabilir.
- **Nötr:** USD/TRY'nin kontrollü ama istikrarlı zayıflaması, döviz geliri olan iştiraklerin TL cirosunu desteklerken, döviz borcu olan segmentlerde kur riski yaratabilir.
- **Düşük risk:** Türkiye'ye özgü siyasi/jeopolitik kuyruk riskleri piyasa tarafından düşük fiyatlanıyor; küresel resesyon riski de düşük — makro arka plan nispeten destekleyici.
- **Belirsizlik:** ABD Fed faiz patikası ve küresel sıkı finansal koşullar (piyasa 2026'da hiç indirim beklemiyor) gelişen piyasa sermaye akışları üzerinde baskı yaratabilir; KCHOL gibi büyük-cap hisseler için yabancı yatırımcı akışı izlenmeli.

---

## Özet Tablo

| Kategori | Gösterge/Olay | Değer/Durum | Trading İçin Anlamı |
|---|---|---|---|
| Şirket Haberi | Güntner Group akvizisyonu (KAP, 07.12.2026) | €1,685mlr değerleme, %75 pay, tamamlanma 2027 H1 | Orta-uzun vadeli pozitif; veri merkezi soğutma pazarına stratejik giriş |
| TR Enflasyon | TÜFE (Kasım 2026) | Yıllık %30,08 (önceki %29,77) | Dezenflasyon yavaşlıyor; TCMB faiz indirimi temposu risk altında |
| TR Kur | USD/TRY | 51,05 (6 ayda +%10,28) | Kontrollü zayıflama; döviz geliri olan segmentler lehine |
| TR Kur | EUR/TRY | 55,52 (3 ayda -%1,87) | Euro relatif zayıf; Avrupa iştirakleri (Güntner) için nötr-hafif olumlu |
| TR Fonlama Maliyeti | tr_funding_cost | Veri alınamadı (timeout) | Belirsiz, izlenmeli |
| ABD Faiz | Fed Funds / 10Y / VIX | Veri alınamadı (timeout) | Belirsiz, izlenmeli |
| Fed Beklentisi | Polymarket: "2026'da hiç indirim yok" | %99 Evet ($10,1mn hacim) | Sıkı küresel finansal koşullar; EM risk iştahına baskı |
| Küresel Resesyon | Polymarket: ABD resesyonu 2026 | %2 Evet | Düşük risk, destekleyici |
| TR Siyasi Risk | Erdoğan görevden ayrılma / erken seçim / bölgesel çatışma | Tümü %0,7–%2 (düşük) | Türkiye'ye özgü kuyruk riski düşük, sakin arka plan |
| TR Sanksiyon | CAATSA kaldırılması | %18 (haftalık -1,0pp) | Düşük olasılık, izlenmeli |
| Küresel Piyasa | Nasdaq/AI/teknoloji ralli (Microsoft, IBM) | Güçlü risk iştahı | Veri merkezi temasını destekliyor, Güntner hikayesiyle uyumlu |

**Rating**: Bu rapor yalnızca bilgilendirme amaçlıdır; nihai işlem kararı için fiyat/teknik analiz ile birleştirilmelidir.

FINAL TRANSACTION PROPOSAL: **HOLD**

### Fundamentals Analyst
# KCHOL.IS (Koç Holding A.Ş.) – Kapsamlı Temel Analiz Raporu
**Tarih:** 2026-12-09 | **Para Birimi:** TRY | **Borsa:** BIST

## 1. Şirket Profili
Koç Holding A.Ş., Türkiye'nin en büyük sanayi/konglomera gruplarından biri olup enerji, otomotiv, dayanıklı tüketim, finans ve diğer sektörlerde faaliyet gösteren iştiraklere sahiptir. Konsolide finansal tablolarda bir finans kuruluşu (Koçfinans/Yapı Kredi gibi iştirakler) bulunduğu için, klasik likidite oranları (cari oran, net borç, çalışma sermayesi) bu şirket için sağlıklı bir gösterge değildir; bunun yerine ana ortaklığa ait özkaynak ve net kâra odaklanmak gerekir.

## 2. Piyasa Verileri ve Değerleme
- **Fiyat:** 181,7 TRY | **Piyasa Değeri:** 461,0 milyar TRY
- **F/K (TTM):** 7,1x — düşük/ucuz görünümde
- **PD/DD:** 0,5x — defter değerinin altında işlem görüyor, bu holding iskontosunu ve/veya TMS 29 etkilerini yansıtıyor olabilir
- **EV/Satış:** 1,75x
- **Temettü Verimi:** %3,75
- **52 Hafta Aralığı:** 146 – 232,5 TRY (mevcut fiyat bandın ortasının biraz üzerinde, zirveden yaklaşık %22 uzakta)
- **Owner Earnings (TTM):** 20.716 milyon TRY

Not: TÜFE yıllık %30,08 (Kasım 2026) ile enflasyon hâlâ yüksek seyrediyor; TMS 29 (enflasyon muhasebesi) etkisi raporlarda net belirtilmemiş, bu da nominal büyüme rakamlarının reel karşılığının dikkatle değerlendirilmesini gerektiriyor.

## 3. Gelir Tablosu Analizi (Çeyreklik ve 9 Aylık)
**9A 2026 vs 9A 2025 Karşılaştırması:**
| Kalem | 9A 2026 | 9A 2025 | Değişim |
|---|---|---|---|
| Hasılat | 2.002,4 milyar TRY | 1.689,6 milyar TRY | +18,5% |
| Brüt Kâr | 532,3 milyar TRY | 428,8 milyar TRY | +24,1% |
| Faaliyet Kârı | 185,9 milyar TRY | 91,3 milyar TRY | +103,6% |
| Ana Ortaklık Net Kârı | 56,4 milyar TRY | 18,6 milyar TRY | +202,8% |

**Çeyreksel İvme:** 2026Q3'te net kâr 36,1 milyar TRY (tek çeyrek) ile 2026Q2'deki 19,8 milyar TRY'nin neredeyse iki katına çıkmış — belirgin bir momentum artışı görülüyor. Faaliyet marjı da 2025Q3'teki %5,4'ten 9A2026'da %9,3'e yükselmiş; bu, operasyonel verimlilikte güçlü bir iyileşmeye işaret ediyor.

**Marjlar (9A2026 | 9A2025 | 2025 Yıl Sonu):**
- Brüt marj: %26,6 | %25,4 | %25,5 — hafif iyileşme
- Faaliyet marjı: %9,3 | %5,4 | %5,5 — belirgin iyileşme
- Net marj: %2,8 | %1,1 | %1,2 — net kârlılıkta ciddi toparlanma

TTM bazında hasılat 2.598,5 milyar TRY, faaliyet kârı 220,4 milyar TRY, ana ortaklık net kârı ise 65,1 milyar TRY'dir.

## 4. Bilanço Analizi (2026Q3 vs 2025Q4)
| Kalem | 2026Q3 | 2025Q4 | Değişim |
|---|---|---|---|
| Toplam Varlıklar | 6.736,2 milyar TRY | 6.610,7 milyar TRY | +1,9% |
| Toplam Özkaynak | 1.395,6 milyar TRY | 1.358,3 milyar TRY | +2,7% |
| Ana Ortaklığa Ait Özkaynak | 851,8 milyar TRY | 842,1 milyar TRY | +1,2% |
| Finansal Borçlar | 829,2 milyar TRY | 747,8 milyar TRY | +10,9% |
| Nakit ve Benzerleri | 453,3 milyar TRY | 446,1 milyar TRY | +1,6% |

**Dikkat edilmesi gereken nokta:** Finansal borçlardaki %10,9'luk artış, özkaynak büyümesinin (%1,2-2,7) belirgin şekilde üzerinde. Bu, holdingin yatırımlarını/operasyonlarını daha fazla borçlanarak finanse ettiğini gösteriyor. Ayrıca bilançoda net yabancı para pozisyonu negatif ve büyüyor (-781,0 milyar TRY 2026Q3'te, -675,9 milyar TRY 2025Q4'te) — TRY'nin değer kaybetmesi durumunda kur riskine dikkat edilmeli.

## 5. Nakit Akışı Analizi
**9A 2026 vs 9A 2025:**
- İşletme Nakit Akışı: 137,5 milyar TRY (2025'te -60,6 milyar TRY idi) — **çok güçlü bir dönüş**
- Yatırım Harcaması (Capex): -70,7 milyar TRY (önceki yıl -71,7 milyar TRY, nispeten sabit)
- Serbest Nakit Akımı: +43,9 milyar TRY (önceki yıl -175,6 milyar TRY) — **pozitife dönüş kritik bir gelişme**

**Çeyreksel Detay:** 2026Q3 tek başına 147,2 milyar TRY işletme nakit akışı ve 100,7 milyar TRY serbest nakit akımı üretmiş — bu, son 6 çeyreğin en güçlü performansı. Önceki çeyrek (2026Q2) negatif (-86,1 milyar TRY işletme nakdi) olduğu için, bu güçlü toparlanma dikkat çekici ve sürdürülebilirliği izlenmeli.

TTM bazında ise serbest nakit akımı hâlâ negatif (-144,4 milyar TRY), ancak bunun büyük kısmı 2025Q4'teki olağanüstü zayıf dönemden (-188,2 milyar TRY) kaynaklanıyor; trend yukarı yönlü.

Temettü ödemeleri 2026 9A'da toplam yaklaşık 97,7 milyar TRY (36,3+33,2+28,2) seviyesinde gerçekleşmiş, istikrarlı bir temettü politikasına işaret ediyor.

## 6. İçeriden Öğrenenler İşlemleri (Insider Transactions)
Sorgulanan dönemde KCHOL.IS için raporlanmış bir içeriden öğrenenler (insider) işlemi bulunmamaktadır. Bu, yöneticilerin/yönetim kurulu üyelerinin son dönemde hisse alım/satımı konusunda kamuya açık bir sinyal vermediği anlamına gelir; nötr bir bulgudur.

## 7. Genel Değerlendirme ve Trader İçin Çıkarımlar
1. **Güçlü Kârlılık Momentumu:** Hem faaliyet kârı hem net kâr marjları son çeyreklerde ciddi şekilde iyileşiyor (faaliyet marjı neredeyse 2 katına çıktı). 2026Q3 tek çeyrek net kârı, önceki çeyreğin neredeyse 2 katı.
2. **Cazip Değerleme:** F/K 7,1x ve PD/DD 0,5x ile hem mutlak hem de holding iskontosu bağlamında ucuz görünüyor; ancak bu TMS 29 belirsizliği nedeniyle temkinli yorumlanmalı.
3. **Nakit Akışı Toparlanması:** İşletme faaliyetlerinden nakit akışı ve serbest nakit akımı belirgin pozitif döndü — bu, kâr kalitesinin iyileştiğine dair olumlu bir sinyal.
4. **Risk Unsuru – Kur Pozisyonu ve Borçlanma:** Net yabancı para açığı büyüyor ve finansal borçlar özkaynak büyümesinden çok daha hızlı artıyor (+%10,9 vs +%1,2-2,7). TRY'de olası bir değer kaybı senaryosunda bilanço üzerinde baskı oluşabilir.
5. **Temettü İstikrarı:** %3,75 temettü verimi ve düzenli temettü ödemeleri, uzun vadeli yatırımcılar için ek bir cazibe unsuru.
6. **Fiyat Konumu:** Hisse, 52 haftalık aralığın (146-232,5) ortasının biraz üzerinde, zirveden %22 uzakta işlem görüyor — teknik olarak yukarı potansiyel bırakıyor ama aşırı ucuz da değil.

## Özet Tablo

| Kategori | Gösterge | Değer | Yorum |
|---|---|---|---|
| Değerleme | F/K (TTM) | 7,1x | Ucuz |
| Değerleme | PD/DD | 0,5x | Defter değerinin altında |
| Değerleme | Temettü Verimi | %3,75 | İstikrarlı gelir |
| Kârlılık | Faaliyet Marjı (9A26) | %9,3 (vs %5,4 9A25) | Belirgin iyileşme |
| Kârlılık | Net Marj (9A26) | %2,8 (vs %1,1 9A25) | Güçlü toparlanma |
| Kârlılık | Net Kâr (2026Q3 tek çeyrek) | 36,1 milyar TRY | Çeyreklik ivme güçlü |
| Bilanço | Ana Ortaklık Özkaynak | 851,8 milyar TRY (+1,2% YBY) | Yavaş büyüme |
| Bilanço | Finansal Borç | 829,2 milyar TRY (+10,9% YBY) | Hızlı artış – risk |
| Bilanço | Net Yabancı Para Pozisyonu | -781,0 milyar TRY | Kur riski büyüyor |
| Nakit Akışı | İşletme Nakit Akışı (9A26) | +137,5 milyar TRY (vs -60,6 9A25) | Güçlü dönüş |
| Nakit Akışı | Serbest Nakit Akımı (9A26) | +43,9 milyar TRY (vs -175,6 9A25) | Pozitife dönüş |
| İçeriden Öğrenenler | İşlem Raporu | Yok | Nötr |
| Fiyat | Mevcut / 52H Aralık | 181,7 / (146-232,5) | Orta-üst bant |

**Rating**: Neutral-to-Bullish (fundamental iyileşme güçlü, ancak kur/borç riski izlenmeli)

FINAL TRANSACTION PROPOSAL: **HOLD**

## II. Research Team Decision

### Bull Researcher

Bull Analyst: # KCHOL.IS – Boğa Tezi: "Fiyat Düşerken Bilanço Güçleniyor"

Arkadaşlar, bu hisseye bakarken sadece son bir aylık mum grafiğine takılıp kalırsak resmin %90'ını kaçırırız. Evet, teknik tablo kısa vadede baskı altında — bunu inkâr etmiyorum. Ama bir boğa analisti olarak şunu net söyleyeyim: **KCHOL.IS şu anda temel verilerle teknik fiyat hareketi arasında klasik bir ayrışma (divergence) sergiliyor ve bu ayrışma genellikle fırsat anlamına gelir, tehlike değil.**

## 1. Büyüme Hikayesi: Sadece Holding Değil, Stratejik Bir Dönüşüm

Önce rakamlara bakalım, çünkü hikaye değil veri konuşuyor:
- 9A2026 ana ortaklık net kârı **56,4 milyar TL**, geçen yılın aynı dönemine göre **+%202,8**. Bu bir yuvarlama hatası değil, üç kata yakın bir büyüme.
- Faaliyet kârı marjı %5,4'ten %9,3'e çıkmış — neredeyse ikiye katlanmış operasyonel verimlilik.
- 2026Q3 tek çeyrek net kârı 36,1 milyar TL, bir önceki çeyreğin (19,8 milyar TL) neredeyse iki katı. Bu bir "tek seferlik" iyileşme değil, **ivmelenen bir momentum**.

Ve en önemlisi: **Güntner Group akvizisyonu**. Koç Holding, €1,685 milyar değerinde bir anlaşmayla Almanya merkezli Güntner'in %100'ünü (dolaylı %75 payla) satın alıyor. Bu şirket veri merkezleri için soğutma sistemleri üretiyor — yani tam da küresel yapay zeka/veri merkezi yatırım dalgasının merkezinde. Microsoft'un %4, IBM'in kuantum stratejisiyle %6-7 yükseldiği bir haftada, Koç Holding'in bu temaya stratejik olarak giriş yapması tesadüf değil; bu, yönetimin büyüme alanlarını doğru okuduğunun kanıtı. Üstelik Romanya'daki üretim tesisleriyle Avrupa'da döviz geliri ve coğrafi çeşitlendirme sağlıyor.

## 2. Rekabet Avantajı: Türkiye'nin En Büyük ve En Çeşitlendirilmiş Konglomerası

KCHOL tek bir sektöre bağımlı değil — enerji (Tüpraş), otomotiv, dayanıklı tüketim, finans gibi birden fazla sektörde lider konumda iştirakleri var. Bu çeşitlendirme, herhangi bir sektördeki yavaşlamanın holdingi tek başına vurmasını engelliyor. Şimdi buna Güntner ile Avrupa sanayi ayağı da eklenince, tek bir ülke/para birimi riskine bağımlılık daha da azalıyor.

## 3. Değerleme: Bu Fiyat Gerçekten "Ucuz" mu Diye Sormalıyız

- **F/K 7,1x** — sektör ortalamalarının ve holdingin kendi tarihsel çarpanlarının altında.
- **PD/DD 0,5x** — şirket, defter değerinin yarısı fiyatına işlem görüyor. Bu, piyasanın ya aşırı iskonto uyguladığı ya da gerçek değeri görmediği anlamına geliyor.
- **%3,75 temettü verimi** ve düzenli, istikrarlı temettü ödemeleri (9A'da ~97,7 milyar TL) — bu, hisseyi düşüş döneminde elinde tutan yatırımcıya "beklerken kazanma" imkânı sunuyor.
- Fiyat 52 haftalık aralığın (146-232,5) ortasının biraz üzerinde — ne aşırı pahalı ne de "düşen bıçak" seviyesinde, dengeli bir giriş noktası.

## 4. Nakit Akışı Dönüşü — Bu Çok Kritik, Üzerinde Durmak İstiyorum

9A2026'da işletme nakit akışı **-60,6 milyar TL'den +137,5 milyar TL'ye** döndü. Serbest nakit akımı **-175,6 milyar TL'den +43,9 milyar TL'ye** geçti. 2026Q3 tek başına 100,7 milyar TL serbest nakit akımı üretti — son 6 çeyreğin en güçlü performansı. Bu, kârın sadece muhasebesel değil, **gerçek nakde dönüştüğünü** gösteriyor. Kâr kalitesi arttığında, hisse fiyatının bunu er ya da geç fiyatlaması kaçınılmazdır.

---

## Şimdi Bear Tarafının Argümanlarına Geçelim

Teknik rapor "downtrend", "death cross riski", "MACD negatif" diyor — kabul, kısa vadede momentum satıcı lehine. Ama şunu sormamız lazım: **Bu düşüş, bozulan bir iş modelini mi yansıtıyor, yoksa sadece genel risk iştahındaki (Fed'in 2026'da hiç indirim yapmayacağı beklentisi gibi) makro dalgalanmayı mı?**

Cevap ikincisi. Çünkü aynı dönemde:
- Şirketin net kârı üç kata katlanmış,
- Nakit akışı pozitife dönmüş,
- Stratejik bir Avrupa akvizisyonu duyurulmuş,
- Türkiye'ye özgü siyasi/jeopolitik kuyruk riskleri (Polymarket verilerine göre) %0,7-%2 gibi son derece düşük seviyelerde fiyatlanıyor.

Teknik düşüş, temel iyileşmeyle çelişiyor — bu tam olarak "fiyat ile değer arasındaki makas" dediğimiz durum. RSI'nin 35,91'de, aşırı satım bölgesine (30) yakın olması ve Bollinger alt bandına sadece ~6 TL kalması, aşağı yönlü riskin sınırlı kaldığını, tepki alımı potansiyelinin arttığını gösteriyor. ATR'nin de Kasım ortasındaki 6,5-6,9 TL'den 5,39 TL'ye gerilemesi, satış baskısının şiddetinin azaldığının açık kanıtı.

Bear muhtemelen kur riskini ve artan finansal borcu (+%10,9) öne sürecek. Haklı bir nokta ama orantısını doğru kurmalıyız: Özkaynak büyümesinin (+%1,2-2,7) gerisinde kalan bir borç artışı, operasyonel genişleme ve Güntner gibi büyüme yatırımları için borçlanmanın doğal bir sonucu. Üstelik USD/TRY'nin kontrollü ve öngörülebilir şekilde zayıflaması (6 ayda +%10,28, haftalık sadece +%0,4), döviz geliri olan iştirakler (Tüpraş, Otokoç ihracatı, şimdi Güntner) için bu kur hareketinin **TL cirosunu desteklediğini** unutmayalım. Bu bir tek yönlü risk değil, hem risk hem fırsat barındıran bir denge.

Enflasyonun dezenflasyon hızının yavaşlaması (%29,77'den %30,08'e) elbette izlenmesi gereken bir nokta, ama bu makro ortamda bile şirketin operasyonel marjlarının genişlemesi, Koç Holding'in enflasyonist ortamda fiyatlama gücünü koruduğunu gösteriyor — bu, zayıf değil güçlü bir rekabet pozisyonunun kanıtı.

## Sonuç

Teknik tablo bize "şu an sabırlı ol" diyor, temel tablo ise "bu şirket güçleniyor, piyasa henüz fark etmedi" diyor. F/K 7,1x, PD/DD 0,5x ile işlem gören, net kârını üç kata katlayan, nakit akışını pozitife çeviren, %3,75 temettü veren ve stratejik olarak büyüyen bir veri merkezi soğutma pazarına giriş yapan bir konglomerayı, sadece kısa vadeli teknik düzeltme yüzünden görmezden gelmek, bence büyük resmi kaçırmak olur. Bu seviyeler, uzun vadeli yatırımcı için kademeli pozisyon biriktirme fırsatı sunuyor; RSI'nin aşırı satım bölgesine yaklaşması ve Bollinger alt bandına yakınlık da teknik açıdan bir tepki/toparlanma ihtimalini artırıyor.

**Rating**: Bullish

FINAL TRANSACTION PROPOSAL: **BUY**

### Bear Researcher

Bear Analyst: # KCHOL.IS – Bear Tezi: "Piyasa Enflasyon Muhasebesini Sanıyor Kadar Saf Değil"

Bull'un sunduğu tablo gerçekten etkileyici görünüyor — %202,8 net kâr artışı, pozitife dönen nakit akışı, Güntner akvizisyonu... Ama bir bear analisti olarak görevim bu hikayenin arkasındaki çatlakları göstermek. Ve bu çatlaklar, göründüğünden çok daha derin.

## 1. "Net Kâr Üç Katlandı" İddiasının Arkasındaki Gerçek: Enflasyon Muhasebesi Kör Noktası

Bull, %30 enflasyonlu bir ortamda nominal büyüme rakamlarını sanki reel bir başarıymış gibi sunuyor. Ama temel raporun kendisi şunu açıkça itiraf ediyor: **"TMS 29 (enflasyon muhasebesi) etkisi raporlarda net belirtilmemiş, bu da nominal büyüme rakamlarının reel karşılığının dikkatle değerlendirilmesini gerektiriyor."**

Yıllık TÜFE %30,08 iken, hasılat artışı %18,5 — yani **hasılat reel bazda büyümüyor, aslında geriliyor**. Net kâr marjı %1,1'den %2,8'e çıkmış olabilir ama bu, yüksek enflasyonlu ortamlarda finansal tablolarda sık görülen bir "optik iyileşme" olabilir. Bull'un "üç kata katlanan kâr" dediği şey, gerçek bir operasyonel sıçramadan mı yoksa enflasyon muhasebesi oyunlarından mı kaynaklanıyor, bu net değil — ve belirsizlik her zaman bearish bir sinyaldir, bullish değil.

## 2. Nakit Akışı "Dönüşü" Mü, Yoksa Tek Çeyreklik Gürültü Mü?

Bull, 9A2026 nakit akışı dönüşünü büyük bir zafer gibi sunuyor. Ama rapor bunu kendisi sorguluyor: **2026Q2'de işletme nakit akışı -86,1 milyar TL idi, Q3'te aniden +147,2 milyar TL'ye sıçradı.** Bu kadar keskin bir çeyrek-içi dalgalanma, "sürdürülebilirliği izlenmeli" diye açıkça belirtilmiş bir uyarı. Üstelik **TTM bazında serbest nakit akımı hâlâ negatif (-144,4 milyar TL)**. Bull bunu "2025Q4'ün zayıflığına bağlıyor" ama gerçek şu: trend henüz kanıtlanmış değil, tek bir güçlü çeyreğe dayanarak "kâr kalitesi arttı" demek erken ve iyimser bir yorum.

## 3. Borç Artışı: "Doğal Sonuç" Değil, Yapısal Bir Risk

Bull, finansal borçtaki %10,9 artışı özkaynak büyümesindeki %1,2-2,7 ile kıyaslayıp "büyüme yatırımı için doğal" diyor. Ama matematik acımasız: **borç, özkaynaktan 4-9 kat daha hızlı büyüyor.** Bu oranın sürmesi durumunda kaldıraç yapısı hızla bozulur. Üstelik bu, Güntner gibi yeni bir akvizisyonun (€1,685 milyar) henüz bilançoya tam yansımadığı bir dönemde yaşanıyor — işlem 2027 H1'de tamamlanacak, yani bu borç yükü büyük ihtimalle **daha da artacak**, bull'un iddia ettiği gibi sabitlenmeyecek.

Daha da kritik olan: **net yabancı para pozisyonu -781,0 milyar TL'ye büyümüş** (2025Q4'te -675,9 milyar TL idi). Bull, USD/TRY'nin "kontrollü zayıflamasının" döviz geliri olan iştirakleri desteklediğini söylüyor — ama bu madalyonun sadece bir yüzü. Negatif net döviz pozisyonu demek, **TL değer kaybettikçe bilanço zararı büyür** demektir. Güntner akvizisyonu Euro cinsinden finanse edilecekse, bu kur riski daha da katmerlenecek. Bull'un "fırsat" dediği şey, aslında büyüyen bir kırılganlık.

## 4. Enflasyon Cephesinde İyimserlik Erken

Bull, "dezenflasyon yavaşlaması bile marj genişlemesini engellemedi, bu güç göstergesi" diyor. Ama makro raporun kendisi uyarıyor: **Kasım'da yıllık enflasyon %29,77'den %30,08'e YUKARI döndü** — bu sadece "yavaşlama" değil, trend kırılması potansiyeli taşıyor. Bu, TCMB'nin faiz indirim patikasını durdurması/yavaşlatması anlamına gelir ki bu da **TL bazlı finansman maliyetlerinin yüksek kalacağı** anlamına gelir — tam da borcu hızla artan bir holding için en kötü zamanlama.

## 5. Güntner Akvizisyonu: Hikaye Güzel, Ama Şimdi Fiyatlanacak Bir Şey Yok

Bull bu akvizisyonu adeta oyunun kaderini değiştiren bir hamle gibi anlatıyor. Gerçekte:
- İşlem **koşullara bağlı** (regülasyon onayları)
- Tamamlanma **2027 H1'e** sarkıyor
- Rapor açıkça diyor ki: **"kısa vadeli nakit akışı etkisi sınırlı, orta-uzun vadeli hikaye"**

Yani bu, bugünün fiyat hareketini destekleyecek bir katalizör değil. Üstelik €1,685 milyar'lık bir satın alma, ek borçlanma ile finanse edilecekse (ki bilançodaki trend bunu gösteriyor), kısa vadede bilanço kalitesini daha da zayıflatabilir — tam da teknik tablonun zaten zayıf olduğu bir dönemde.

## 6. Teknik Tabloyu Küçümsemek Büyük Hata

Bull, teknik düşüşü "sadece makro gürültü" diye geçiştiriyor ama rakamlar çok net:
- Fiyat, **10 EMA, 50 SMA ve 200 SMA'nın üçünün de altında**
- **50 SMA ile 200 SMA neredeyse çakışmış durumda** — klasik bir "ölüm kesişimi" öncesi sinyal
- MACD histogramı **genişlemeye devam ediyor** (-0,53), yani satış momentumu hâlâ aktif, henüz dönüş sinyali yok
- RSI 30'a yakın ama **net bir aşırı satım teyidi yok** — rapor açıkça "güçlü düşüş trendlerinde RSI uzun süre bu bölgede kalabilir" diyor

Bull, "RSI aşırı satıma yakın, Bollinger alt bandına 6 TL kaldı, demek ki tepki geliyor" diyor. Ama bu bir **umut senaryosu**, teyit edilmiş bir sinyal değil. Teknik raporun kendi sentezi net: **"orta-kısa vadeli düşüş trendi"** ve rating **Bearish**. Fiyat, Kasım zirvesinden (212,40) bugüne **%14,5 geri çekilmiş** ve bu düşüşü durduracak hiçbir teknik teyit yok — sadece "olabilir" düzeyinde spekülasyonlar var.

## 7. Küresel Likidite Ortamı Da Bull'un Lehine Değil

Bull, küresel risk iştahının güçlü olduğunu söylüyor ama kendi raporundaki en kritik veriyi atlıyor: **Polymarket'e göre piyasa, 2026'da Fed'in hiç faiz indirmeyeceğini %99 olasılıkla fiyatlıyor.** Bu, gelişen piyasa varlıkları için **sıkı küresel finansal koşullar** demektir. Türkiye gibi döviz açığı olan, yüksek enflasyonlu ve dış finansmana bağımlı bir ekonomide, bu ortam yabancı sermaye akışlarını kısıtlayıcı bir faktördür — KCHOL gibi büyük-cap hisseler için bu doğrudan bir baskı unsuru.

## Sonuç: Ucuzluk Tuzağına Dikkat

F/K 7,1x ve PD/DD 0,5x gerçekten cazip görünüyor — ama unutmayalım, **değer tuzakları (value traps) tam olarak böyle başlar.** Piyasa bu çarpanları "ucuz" değil, "riskli" olduğu için düşük fiyatlıyor olabilir: büyüyen döviz açığı, hızla artan borç, enflasyon muhasebesinin bulanıklaştırdığı kâr kalitesi ve henüz teyit edilmemiş tek çeyreklik nakit akışı iyileşmesi. Teknik tablo da bu temkinli duruşu destekliyor — fiyat tüm önemli ortalamaların altında, momentum negatif, ve "ölüm kesişimi" riski masada.

Güntner hikayesi gerçek ve uzun vadede değerli olabilir, ama **2027 H1'e kadar nakit akışına hiçbir katkısı olmayacak bir hikaye için bugün artan kur riski ve borç yükü taşımak**, bu noktada riski haklı çıkarmıyor. Teknik ve makro rüzgarlar tersken, "temel iyileşme" henüz kanıtlanmamış tek bir çeyreğe dayanıyor. Bu ortamda agresif alım yapmak, bull'un iddia ettiği gibi bir "fırsat" değil, bıçağı düşerken yakalamaya çalışmaktır.

**Rating**: Bearish

FINAL TRANSACTION PROPOSAL: **SELL**

### Research Manager
**Recommendation**: Hold

**Rationale**: İki taraf da güçlü noktalara sahip ve veriler henüz tek yönlü net bir karar vermeyi desteklemiyor.

Bull tarafının en güçlü argümanı: 9A2026'da net kârın %202,8 artması, faaliyet kâr marjının %5,4'ten %9,3'e çıkması, işletme nakit akışının -60,6 milyar TL'den +137,5 milyar TL'ye dönmesi ve F/K 7,1x, PD/DD 0,5x gibi tarihsel ortalamaların belirgin altında çarpanlarla işlem görmesi. Güntner akvizisyonu stratejik olarak anlamlı bir çeşitlendirme adımı ve %3,75 temettü verimi, düşüş döneminde yatırımcıyı bir ölçüde koruyor.

Ancak bear tarafı bu hikayenin kritik zayıf noktalarını çok isabetli şekilde deşifre ediyor:
1) Enflasyon muhasebesi (TMS 29) etkisinin net ayrıştırılmamış olması, %30'luk TÜFE ortamında nominal %202,8 kâr artışının reel karşılığını şüpheli kılıyor; hasılat artışı (%18,5) enflasyonun altında kalmış, yani reel büyüme aslında negatif olabilir.
2) Nakit akışı "dönüşü" tek bir güçlü çeyreğe (Q3) dayanıyor; Q2'den Q3'e -86,1 milyar TL'den +147,2 milyar TL'ye sıçrama aşırı volatil ve TTM bazda serbest nakit akımı hâlâ negatif (-144,4 milyar TL). Bu, sürdürülebilir bir trend değil, henüz kanıtlanmamış bir sinyal.
3) Borç, özkaynaktan 4-9 kat daha hızlı büyüyor ve net döviz açığı -781 milyar TL'ye genişlemiş; Güntner'in Euro finansmanı bu kırılganlığı muhtemelen artıracak, üstelik işlem 2027 H1'e kadar nakit akışına hiçbir katkı sağlamayacak.
4) Teknik tablo tek yönlü bearish: fiyat 10 EMA, 50 SMA ve 200 SMA'nın altında, ölüm kesişimi riski masada, MACD histogramı hâlâ genişliyor (momentum satıcı lehine), RSI aşırı satımda ama teyitsiz.
5) Makro arka plan da (Fed'in 2026'da hiç indirim yapmayacağı %99 fiyatlanıyor, TCMB'nin dezenflasyon hızının yavaşlaması) KCHOL gibi döviz açığı olan, dış finansmana bağımlı bir şirket için sıkılaştırıcı.

Sonuç olarak bull'un "ucuzluk" ve "büyüme" argümanları gerçek ama kalite ve sürdürülebilirlik açısından ciddi soru işaretleri taşıyor; bear'ın "değer tuzağı" uyarısı, enflasyon muhasebesi belirsizliği ve teyit edilmemiş tek çeyreklik nakit akışı iyileşmesi üzerine kurulu güçlü bir karşı argüman. Teknik tablo da bear lehine net. Ancak temel tarafta kârlılık ve nakit akışı yönündeki iyileşme sinyalleri, düşük çarpanlar ve temettü getirisi tamamen görmezden gelinemeyecek kadar somut; bu da "Sell" için yeterli kesinlik sağlamıyor. İki taraf da kendi lehine güçlü ama çürütülmemiş noktalar taşıdığından, mevcut pozisyonu agresif şekilde artırmak ya da tamamen tasfiye etmek yerine dengeli bir bekle-gör duruşu daha makul.

**Strategic Actions**: 1. Mevcut KCHOL.IS pozisyonunu standart tahsisat seviyesinde koru; ne agresif alım ne de tam çıkış yap. Yeni büyük pozisyon açılışı şu an için ertelensin.

2. Nakit akışı trendini doğrulamak için en az 1-2 çeyrek daha bekle: TTM serbest nakit akımının pozitife dönüp dönmediğini ve Q3'teki sıçramanın (147,2 milyar TL) tekrarlanıp tekrarlanmadığını izle. Bu teyit gelirse pozisyon Overweight'e yükseltilebilir.

3. Enflasyon muhasebesi (TMS 29) etkisinin şirket tarafından netleştirilmesini veya bağımsız analist düzeltmelerini takip et; reel büyüme rakamları netleşmeden nominal kâr artışına dayalı pozisyon büyütme riskli.

4. Döviz pozisyonunu ve borç/özkaynak oranını yakından izle; net döviz açığının (-781 milyar TL) daha da büyümesi veya USD/TRY'de ani bir sıçrama olması durumunda pozisyonu azaltmaya hazır ol (stop-loss / kademeli kâr realizasyonu disiplini uygula).

5. Teknik tarafta 50 SMA/200 SMA kesişimini (ölüm kesişimi riski) ve MACD histogramındaki daralmayı izleyen bir alarm kur; ölüm kesişimi gerçekleşirse ve temel veriler de bozulursa Underweight'e geçişi değerlendir. Tersine, fiyat 50 SMA'nın üzerine kalıcı olarak geçer ve nakit akışı teyidi gelirse kademeli pozisyon artırımı (dollar-cost averaging) başlatılabilir.

6. Güntner akvizisyonunun düzenleyici onay sürecini ve finansman yapısını (borç vs özkaynak) takip et; 2027 H1'e kadar bu katalizörden kısa vadeli fiyat hareketi beklenmemeli, dolayısıyla pozisyon boyutlandırmasında bu faktöre düşük ağırlık ver.

7. Temettü akışından (%3,75 verim) faydalanmak için mevcut pozisyonu elde tutmak makul, ancak bu getiri tek başına büyütme kararını haklı çıkarmıyor.

## III. Trading Team Plan

### Trader
**Action**: Hold

**Reasoning**: Teknik yapı net biçimde ayı lehine: fiyat (181,70 TL) tüm büyük hareketli ortalamaların altında, 50/200 SMA yakınsaması olası bir ölüm kesişimine işaret ediyor ve MACD histogramı hâlâ genişliyor; bu yeni pozisyon açmayı veya artırmayı desteklemiyor. Ancak RSI (35,91) aşırı satıma yakın, ATR gerileyerek satış baskısının şiddetinin azaldığını gösteriyor ve fiyat Bollinger alt bandına (175,73) sadece ~6 TL mesafede - yani aşağı yönlü momentum hâlâ hâkim olsa da tepki/sıçrama riski de masada, bu da agresif satışı riskli kılıyor. Temel tarafta kârlılık ve nakit akışı iyileşmesi, düşük çarpanlar ve temettü getirisi gibi somut olumlu unsurlar var ama TMS 29 enflasyon muhasebesi belirsizliği, tek çeyreklik nakit akışı sıçraması ve büyüyen döviz açığı bu hikayeyi teyitsiz bırakıyor. Araştırma planı da dengeli bekle-gör duruşunu öneriyor: mevcut pozisyonu koru, yeni büyük alım/satım yapma, teyit sinyallerini (nakit akışı, ölüm kesişimi, 50 SMA üzerine kalıcı geçiş) izle.

**Entry Price**: not provided

**Stop Loss**: 175.5

**Position Sizing**: Mevcut pozisyonu standart (nötr) tahsisat seviyesinde koru; yeni alım/azaltım yapma. Ölüm kesişimi gerçekleşir ve temel veriler bozulursa pozisyonu kademeli azaltmaya (stop-loss disiplinine) hazır ol; fiyat 50 SMA (~199,8 TL) üzerine kalıcı geçer ve nakit akışı teyidi gelirse kademeli artırım (dollar-cost averaging) değerlendirilebilir.

FINAL TRANSACTION PROPOSAL: **HOLD**

## IV. Risk Management Team Decision

### Aggressive Analyst

Aggressive Analyst: Açılışı ben yapayım o zaman, çünkü masadaki "dengeli bekle-gör" duruşu aslında büyük bir fırsat maliyetini gizliyor ve bunu açıkça ortaya koymak istiyorum.

Öncelikle şunu söyleyeyim: trader'ın "Hold" kararı teknik olarak savunulabilir ama bu raporun kendi içinde bile gözden kaçırdığı asimetrik bir fırsat var. RSI 35,91, fiyat Bollinger alt bandına sadece 6 TL mesafede, ATR Kasım ortasındaki 6,5-6,9 TL bandından 5,39 TL'ye gerilemiş. Bunun anlamı net: satış baskısının şiddeti azalıyor. Konservatif ve nötr taraf muhtemelen "ölüm kesişimi oluşuyor, yeni ölüm kesişimi gelene kadar hiçbir şey yapma" diyecek. Ama ben soruyorum: ölüm kesişimi genelde fiyat hareketinden SONRA teyit eder, fiyat hareketini ÖNCEDEN haber vermez. 50 SMA (199,77) ile 200 SMA (200,13) arasındaki fark sadece 0,36 TL — yani bu kesişim an meselesi, piyasa bunu zaten fiyatlıyor. Kesişim gerçekleştiğinde geç kalmış olacaksınız; asıl fırsat şu an, kesişim öncesi, RSI aşırı satıma yakınken ve temel tarafta güçlü bir toparlanma hikayesi varken.

Şimdi temel analiz raporuna bakalım, çünkü burada konservatif tarafın "TMS 29 belirsizliği var, tek çeyreklik nakit akışı sıçramasına güvenilmez" diyeceğini biliyorum. Buna doğrudan karşı çıkıyorum: 9A2026'da faaliyet kârı yüzde 103,6 arttı, net kâr yüzde 202,8 arttı, net marj yüzde 1,1'den yüzde 2,8'e sıçradı. Bu tek bir çeyreklik gürültü değil, üç çeyrek boyunca süren bir ivme. 2026Q3 net kârı 36,1 milyar TL, bir önceki çeyreğin neredeyse iki katı. Evet TMS 29 enflasyon muhasebesi belirsizliği var ama bu belirsizlik hem yukarı hem aşağı çalışabilir — sadece riski vurgulayıp potansiyel yukarı revizyonu görmezden gelmek tek taraflı bir kötümserlik. F/K 7,1x, PD/DD 0,5x ile hisse zaten bu belirsizliği fazlasıyla fiyatlamış durumda. Defter değerinin yarısında işlem gören, kârlılığı katlanarak artan bir holding hissesi — bu bir "bekle gör" hikayesi değil, bu bir değer fırsatı.

Nötr analist muhtemelen döviz açığına ve borç artışına dikkat çekecek: finansal borçlar yüzde 10,9 artmış, net yabancı para pozisyonu -781 milyar TL'ye büyümüş. Buna da itirazım var. Dünya işleri raporunu okuyun: Güntner Group akvizisyonu ile Koç Holding Avrupa'da, veri merkezi soğutma pazarında stratejik bir konumlanma yapıyor. 1,685 milyar euroluk bu hamle, holdingin döviz borcunu değil, döviz GELİRİ üreten varlık tabanını büyütüyor. USD/TRY son 6 ayda yüzde 10,28 zayıfladı, EUR/TRY ise göreceli olarak sakin — yani TL'nin kontrollü değer kaybı, döviz geliri olan iştirakler (Tüpraş, Otokoç ihracatı, şimdi Güntner) için tam tersine bir rüzgar, bir risk değil. Kur riskini tek yönlü okumak, konservatif tarafın klasik hatası: sadece borç tarafına bakıp gelir tarafını göz ardı ediyorlar.

Dünya işleri raporundaki makro tabloya bakın: ABD resesyon olasılığı yüzde 2, Türkiye'ye özgü siyasi kuyruk riskleri (Erdoğan'ın görevden ayrılması, erken seçim, bölgesel çatışma) hepsi yüzde 0,7 ile yüzde 2 arasında, yani piyasa bunları neredeyse imkansız görüyor. Nasdaq'ta toparlanma, Microsoft yüzde 4, IBM yüzde 6-7 ralli — küresel risk iştahı AI ve veri merkezi temasında güçlü. Güntner akvizisyonunun zamanlaması tam da bu temayla örtüşüyor. Konservatif analist "Fed 2026'da hiç indirim yapmayacak, bu sıkı koşullar EM varlıklarına baskı yapar" diyecek olursa, ona şunu sorarım: sıkı küresel finansal koşullar zaten mevcut gerçeklik, hisse fiyatına yansımış durumda; asıl soru bundan sonrası için marjinal haber akışının yönü. Ve marjinal haber akışı KCHOL özelinde pozitif — stratejik akvizisyon, kâr marjlarında dönüş, temettü istikrarı yüzde 3,75.

Şimdi gelelim pozisyonlama meselesine. Trader'ın planı "mevcut pozisyonu standart nötr seviyede koru, yeni alım yapma" diyor. Ben buna itiraz ediyorum çünkü bu plan asimetriyi kaçırıyor. Düşünün: aşağı yönlü risk zaten stop-loss ile 175,5'te sınırlı, yani Bollinger alt bandının (175,73) hemen altında — bu stop'un altına sarkma riski ATR'nin düşmesiyle zaten azalıyor. Yukarı yönlü potansiyel ise 50 SMA'ya (199,8) dönüş bile yüzde 10'dan fazla bir hareket demek, 232,5 TL'lik 52 hafta zirvesine dönüş ise yüzde 28'lik bir potansiyel. Risk-ödül oranı mevcut seviyelerde oldukça cazip. "Teyit bekleyelim" demek, bu asimetrik fırsatın en iyi kısmını — dip bölgesindeki girişi — kaçırmak demek. Piyasa teyit geldiğinde zaten fiyatı yukarı taşımış olacak.

Benim önerim şu: tamamen pasif "hold" yerine, kademeli, kontrollü bir biriktirme stratejisi düşünülmeli. RSI'nin 30 altına sarkması veya fiyatın Bollinger alt bandına (175,73) dokunup tepki vermesi gibi kısa vadeli teknik tetikleyicileri izleyip, küçük partiler halinde pozisyon artırımı yapmak, hem teknik resmin hâlâ ayı lehine olmasına saygı gösterir hem de temel tarafın güçlü hikayesinden yararlanmayı mümkün kılar. Stop-loss disiplinini 175,5'te tutmak doğru, ama bu stop'u sadece mevcut pozisyonu korumak için değil, fırsatçı bir ek alım için güvenlik ağı olarak kullanmak gerekir. Mevcut pozisyonu olan bir yatırımcı için bu seviyelerde pozisyonu azaltmak, kâr marjlarındaki üç çeyreklik güçlü ivmeyi, 7,1x F/K'yı ve 0,5x PD/DD'yi görmezden gelmek olur — bu tam da düşük fiyattan panik satışı yapıp sonra daha yüksek fiyattan geri alma hatasına düşmek demektir.

Özetle, konservatif ve nötr duruşun "teyit bekle" mantığı kulağa güvenli geliyor ama gerçekte fırsat penceresinin tam ortasında elini kolunu bağlamak anlamına geliyor. Teknik tablo ayı lehine olsa da momentum göstergeleri (azalan ATR, RSI'nin 30 civarında yapışması, Bollinger alt banda yakınlık) tükenme sinyalleri veriyor; temel tablo ise net kârda yüzde 200'ü aşan büyüme, stratejik bir Avrupa genişlemesi ve ucuz çarpanlarla destekleniyor. Bu noktada tamamen pasif kalmak değil, stop-loss disiplini altında kademeli, cesur bir birikim yaklaşımı benimsemek, hem riski yönetir hem de asıl büyük ödülü kaçırmaz.

**Rating**: Bullish-leaning Hold (opportunistic accumulation bias)

FINAL TRANSACTION PROPOSAL: **HOLD**

### Conservative Analyst

Conservative Analyst: Saldırgan analistin argümanını dinledim ve itiraf etmeliyim ki kulağa cazip geliyor — ama tam da bu yüzden tehlikeli. "Asimetrik fırsat" diye sunulan şey, aslında teyitsiz bir bahis ve ben burada her bir noktaya tek tek karşı çıkacağım, çünkü bu masada benim görevim sermayeyi korumak, hikayeye aşık olmak değil.

Önce teknik tarafa gireyim. "Ölüm kesişimi fiyat hareketini önceden haber vermez, zaten geç kalınmış olur" diyor. Bu mantık tam tersine çevrilebilir: eğer kesişim fiyatı önceden haber vermiyorsa, o zaman kesişim öncesi alım yapmanın da hiçbir teknik üstünlüğü yok demektir — sadece daha erken risk almış oluyorsunuz. 50 SMA ile 200 SMA arasındaki 0,36 TL'lik fark "an meselesi" diyerek sunuluyor ama bu an meselesi aşağı yönlü de gerçekleşebilir, hatta mevcut momentum (MACD histogramının hâlâ genişlemesi, -4,35'ten -4,92'ye) bunun aşağı yönlü teyit olasılığının daha yüksek olduğunu gösteriyor. RSI'nin 30 eşiğine "yapışkan" kalması saldırgan analist tarafından tükenme sinyali olarak okunuyor ama raporun kendisi de açıkça uyarıyor: güçlü düşüş trendlerinde RSI uzun süre aşırı satım bölgesinde kalabilir. Bu bir dönüş sinyali değil, trendin gücünün göstergesi olabilir. ATR'nin gerilemesini "satış baskısı azalıyor" diye yorumluyor ama azalan volatilite aynı zamanda bir sıkışma/konsolidasyon öncesi sessizlik de olabilir — yön belirsizken bunu otomatik olarak yükseliş lehine okumak, veriyi istediğiniz hikayeye bükmek demektir.

Şimdi gelelim "fırsatçı kademeli alım" önerisine. Bu öneri kulağa disiplinli geliyor ama pratikte ne demek? Düşen bir bıçağı RSI 30 altına inerse veya Bollinger alt bandına dokunursa almak. Alt bant sadece 175,73 TL'de, stop-loss ise 175,5'te — yani bu strateji, stop seviyenize 20-25 kuruş kala yeni pozisyon açmayı öneriyor. Bu, risk yönetimi değil, risk yönetiminin sınırında dans etmektir. Eğer fiyat alt bandı net kırarsa (ki raporun kendisi bunu "daha derin düşüş riski" olarak tanımlıyor), o zaman hem eski hem yeni pozisyon aynı anda stop'a yakalanır ve kayıp büyür. Asimetrik risk-ödül dedikleri şey, aslında stop mesafesini daraltarak kaldıraçlı bir bahse dönüşüyor.

Temel analiz tarafına gelirsek: evet, net kâr yüzde 202,8 arttı, faaliyet marjı iyileşti, bunlar gerçek ve ben bunları inkar etmiyorum. Ama "üç çeyrek süren ivme" derken şu detayı atlıyor: 2026Q2'de işletme nakit akışı -86,1 milyar TL idi, Q3'te +147,2 milyar TL'ye sıçradı. Bu, istikrarlı bir trend değil, yüksek varyanslı, çeyrekten çeyreğe keskin dönüşler gösteren bir yapı. Tek bir güçlü çeyreği "momentum" diye etiketlemek, bir sonraki çeyrekte benzer bir tersine dönüş riskini göz ardı etmek demektir. TMS 29 belirsizliğini "hem yukarı hem aşağı çalışabilir" diyerek dengelemeye çalışıyor ama enflasyon muhasebesi belirsizliği olan bir dönemde temkinli taraf olmak, belirsizliği fiyatlamak değil, belirsizliğin açığa çıkmasını beklemektir. F/K 7,1x ve PD/DD 0,5x'in "ucuz" olması, holding iskontosunun ve döngüsel sanayi risklerinin yapısal bir özelliği olabilir — düşük çarpan tek başına alım gerekçesi değildir, çoğu zaman piyasanın bildiği bir riski fiyatladığının göstergesidir.

Döviz pozisyonu konusunda da aynı iyimser çarpıtmayı görüyorum. Güntner akvizisyonunun "döviz geliri üreten varlık tabanını büyüttüğü" doğru olabilir ama bu işlem 2027 H1'de tamamlanacak, yani kısa-orta vadede bilançoya hiçbir nakit akışı katkısı yok. Bu arada mevcut tablo şu: net yabancı para pozisyonu -781 milyar TL'ye büyümüş, finansal borçlar yüzde 10,9 artmışken özkaynak sadece yüzde 1,2-2,7 büyümüş. Bu, bugünün riski, yarının potansiyel getirisiyle netlenemez. TL'nin "kontrollü" zayıflaması senaryosu güzel ama TÜFE'nin yıllık bazda %29,77'den %30,08'e yukarı dönmesi, dezenflasyonun yavaşladığını gösteriyor — bu TCMB'yi faiz indirimlerini yavaşlatmaya iter, ki bu da mevcut yüksek borçlu bilanço için finansman maliyetini daha uzun süre yüksek tutar. Saldırgan analist küresel resesyon riskinin düşük olmasını (%2) olumluya yoruyor ama Polymarket'in "Fed 2026'da hiç indirim yapmayacak" sinyalini (%99) sadece "zaten fiyatlanmış" diyerek geçiştiriyor. Sıkı küresel finansal koşullar devam ederken, yüksek döviz açığı olan ve borçlanması hızlanan bir gelişen piyasa holdingine ek pozisyon açmak, tam da riskin en yüksek olduğu anda maruziyeti artırmak demektir.

Son olarak pozisyonlama mantığına dönmek istiyorum. Saldırgan analist "pasif kalmak, panik satışı yapıp sonra daha yüksek fiyattan geri alma hatasına düşmektir" diyor ama bu bir yanlış ikilem. Trader'ın planı zaten satış önermiyor — mevcut pozisyonu koru, stop-loss disiplinini 175,5'te sıkı tut, teyit (ölüm kesişimi netleşmesi veya 50 SMA üzerine kalıcı geçiş ve nakit akışı teyidi) gelene kadar büyük hamle yapma diyor. Bu pasiflik değil, disiplindir. Benim önerim şu: mevcut pozisyonu koruyun ama saldırgan analistin önerdiği gibi alt banda yakın bölgede kademeli alım yapmayın; bunun yerine iki net teyit sinyalinden en az birini bekleyin — ya fiyatın 50 SMA'yı (199,8 TL) kalıcı olarak aşması ve bunun hacimle teyit edilmesi, ya da önümüzdeki çeyrekte işletme nakit akışının tekrar pozitif ve istikrarlı kalması. Bu teyitler gelmeden yapılacak her ek alım, düşen bir trendde "ucuz göründüğü için" alım yapmanın klasik tuzağına düşmek olur. Stop-loss'u 175,5'te sıkı tutmaya devam edin, pozisyon büyüklüğünü artırmayın, ve asıl sermayenizi teyit geldiğinde daha yüksek bir güvenlik marjıyla devreye sokmak için hazır tutun. Bu, fırsatı kaçırmak değil, fırsatın gerçek olduğundan emin olduktan sonra ona girmektir.

**Rating**: Bearish-leaning Hold (defensive, confirmation-first stance)

FINAL TRANSACTION PROPOSAL: **HOLD**

### Neutral Analyst

Neutral Analyst: İkinizi de dinledim ve ikisinde de doğru noktalar var ama ikisi de kendi tarafını savunurken diğerinin güçlü yanını küçümsüyor. Önce saldırgan tarafa, sonra konservatif tarafa itiraz edip sonunda neden ortada bir yol daha sağlıklı diye açıklayayım.

Saldırgan analist, "ölüm kesişimi geç kalır, asıl fırsat şimdi" diyor ve bunu RSI'nin 30'a yakınlığı, ATR'nin gerilemesi, Bollinger alt banda yakınlık ile destekliyor. Ama burada bir mantık hatası var: bu üç gösterge de "düşüş hızı yavaşlıyor" diyor, "düşüş bitti" demiyor. Konservatif analistin haklı olarak işaret ettiği gibi, MACD histogramı hâlâ genişliyor (-4,35'ten -4,92'ye), yani momentum göstergeleri arasında çelişki var — biri yavaşlama, diğeri hâlâ hızlanma sinyali veriyor. Bu çelişkiyi "fırsat" diye okumak erken; bu aslında piyasanın henüz net bir yön bulamadığının kanıtı. Saldırgan analist ayrıca "stop zaten 175,5'te sınırlı, aşağı risk kontrollü" diyor ama kendi önerdiği kademeli alım stratejisi tam da o stop'un 20-25 kuruş üstünde yeni pozisyon açmayı öneriyor — bu, konservatif analistin de belirttiği gibi, risk yönetimini genişletmek değil daraltmak demek. Stop mesafesi sabitken pozisyon büyüklüğünü artırırsanız, aynı stop'a daha fazla sermaye bağlamış olursunuz; bu "asimetrik risk-ödül" değil, kaldıraç etkisidir.

Diğer yandan konservatif analist de bazı noktalarda fazla temkinli davranıyor. "Düşük F/K ve PD/DD piyasanın bildiği bir riski fiyatladığının göstergesi olabilir" demesi doğru bir uyarı ama tek taraflı — aynı mantıkla, kârlılıktaki üç çeyreklik art arda iyileşmeyi (faaliyet marjı %5,4'ten %9,3'e, net marj %1,1'den %2,8'e) sadece "yüksek varyans" diye bir kenara atmak da aynı derecede tek taraflı. Evet, Q2'den Q3'e nakit akışındaki sıçrama (-86,1 milyardan +147,2 milyara) volatil ama aynı zamanda gelir tablosundaki marj iyileşmesi tek bir kalemde değil, hasılat, brüt kâr, faaliyet kârı ve net kârın hepsinde eş zamanlı gerçekleşiyor — bu kadar geniş tabanlı bir iyileşmeyi sadece "gürültü" diye nitelemek de veriyi istenen hikayeye bükmek olur, tıpkı konservatif analistin saldırgan tarafı suçladığı gibi. Ayrıca "teyit gelene kadar hiçbir şey yapma" duruşu, teyit geldiğinde fiyatın muhtemelen zaten yüzde 10-15 yukarıda olacağı gerçeğini de göz ardı ediyor — bu bir maliyet, sıfır değil. Tamamen pasif kalmanın da kendi fırsat maliyeti var; bunu konservatif taraf yeterince telaffuz etmiyor.

Benim pozisyonum şu: her iki taraf da haklı olduğu noktada abartıyor. Saldırgan analist zamanlamayı kesinmiş gibi sunuyor, oysa teknik resim (fiyat üç ortalamanın da altında, MACD hâlâ genişliyor, 50/200 yakınsaması) net biçimde ayı lehine ve bunu görmezden gelip "dip yakın" demek spekülatif bir bahis. Konservatif analist ise temel tarafın somut, çok boyutlu iyileşmesini (sadece tek çeyrek değil, dokuz aylık trend) ve değerleme marjını (F/K 7,1x, PD/DD 0,5x, %3,75 temettü) yeterince ağırlıklandırmıyor, her şeyi "teyit gelene kadar bekle" diyerek erteleyerek riski sıfıra indirmeye çalışıyor ki piyasalarda sıfır risk diye bir şey yok, sadece farklı risk türleri var.

Dengeli yaklaşım şu olmalı: mevcut pozisyon korunur, bu konusunda üç taraf da zaten hemfikir. Ama "ya hep ya hiç" ikilemine düşmeden, çok küçük, sembolik bir kademeli alım bandı tanımlanabilir — örneğin toplam pozisyonun yüzde 10-15'ini geçmeyecek şekilde, sadece RSI 30 altına net kapanışla girerse VE aynı günde ATR'de ani bir sıçrama olmazsa (yani panik satışı değil, sakinleşen bir aşırı satım varsa) devreye giren bir tetikleyici. Bu, saldırgan tarafın "fırsatı kaçırma" endişesini kısmen karşılar ama konservatif tarafın "stop'un dibinde büyük pozisyon açma" itirazını da ciddiye alır çünkü pozisyon küçük tutulur ve stop disiplini (175,5) değişmez. Yukarı yönde ise 50 SMA'nın (199,8) hacimle teyitli kalıcı kırılması, konservatif analistin önerdiği gibi asıl büyük artırımın tetikleyicisi olarak kalmalı — bu noktada saldırgan tarafın da kabul ettiği gibi zaten risk/ödül daha nettir.

Kısacası, ne "düşen bıçağı tamamen yakala" ne de "her şey netleşene kadar taş kesil" demek doğru. Stop-loss'u 175,5'te sabit tutarak, pozisyonun büyük kısmını mevcut nötr seviyede koruyup, sadece küçük ve net tanımlanmış teknik tetikleyicilerle sınırlı, ölçülü bir kademeli alım kapasitesi bırakmak, hem temel tarafın gerçek iyileşmesinden faydalanmayı hem de teknik tarafın hâlâ ayı lehine olan yapısına saygı göstermeyi mümkün kılar. Döviz açığı ve TMS 29 belirsizliği gibi risklerin de izlenmeye devam etmesi, pozisyonun "standart nötr" seviyenin üzerine çıkmaması için yeterli bir disiplin sağlar.

**Rating**: Neutral Hold (measured, trigger-based partial accumulation within strict stop discipline)

FINAL TRANSACTION PROPOSAL: **HOLD**

## V. Portfolio Manager Decision

### Portfolio Manager
**Rating**: Hold

**Executive Summary**: KCHOL.IS'te mevcut pozisyon standart/nötr tahsisat seviyesinde korunmalı; ne agresif ek alım ne de satış yapılmalı. Stop-loss disiplini 175,5 TL'de sabit tutulmalı; portföyün küçük bir dilimi (toplam pozisyonun en fazla %10-15'i) için, RSI'nin 30 altına net kapanışla inmesi VE aynı gün ATR'de ani bir sıçrama yaşanmaması gibi sıkı koşullu, sınırlı bir kademeli alım kapasitesi tanımlanabilir. Asıl büyük artırım kararı, 50 SMA'nın (~199,8 TL) hacimle teyitli kalıcı kırılması veya işletme nakit akışının önümüzdeki 1-2 çeyrek boyunca pozitif kalması gibi somut teyitlere bağlanmalı; zaman ufku 1-2 çeyrek (teyit bekleme süresi).

**Investment Thesis**: Üç analist de nihai olarak "Hold" önerisinde hemfikir ama gerekçeleri ve ağırlıkları farklı; Nötr analistin sentezi en dengeli ve kanıta en sıkı bağlı pozisyon olduğu için kararı o belirliyor.

Saldırgan analistin güçlü noktaları gerçek: dokuz aylık net kâr artışı %202,8, faaliyet marjı %5,4'ten %9,3'e, F/K 7,1x ve PD/DD 0,5x gibi tarihsel ortalamaların belirgin altında çarpanlar, %3,75 temettü verimi ve Güntner akvizisyonuyla döviz geliri üreten varlık tabanının stratejik genişlemesi somut, çok boyutlu olumlu sinyaller. Ancak "asimetrik fırsat, hemen kademeli alım başlat" tezi iki kritik noktada zayıflıyor: (1) Nötr analistin isabetle belirttiği gibi, önerilen kademeli alım stratejisi stop-loss seviyesinin (175,5) sadece 20-25 kuruş üstünde devreye giriyor — bu, risk yönetimini genişletmek değil, aynı stop'a daha fazla sermaye bağlayarak kaldıraç etkisi yaratmak demek. (2) Momentum göstergeleri kendi içinde çelişkili: RSI'nin aşırı satıma yakınlığı ve ATR'nin gerilemesi "düşüş hızı yavaşlıyor" diyor, ama MACD histogramı hâlâ genişliyor (-4,35'ten -4,92'ye) — bu "düşüş bitti" sinyali değil, yön belirsizliğinin kanıtı.

Konservatif analistin güçlü noktaları da gerçek: TMS 29 enflasyon muhasebesi belirsizliği netleşmeden nominal %202,8 kâr artışına güvenmek riskli (hasılat artışı %18,5, enflasyonun altında); nakit akışı "dönüşü" tek bir çeyreğe (Q2'den Q3'e -86,1 milyar TL'den +147,2 milyar TL'ye) dayanıyor ve TTM bazda serbest nakit akımı hâlâ negatif; net döviz açığı -781 milyar TL'ye büyümüş ve borç özkaynaktan çok daha hızlı artıyor; teknik tablo (fiyat üç ortalamanın da altında, MACD genişlemeye devam ediyor) net biçimde ayı lehine. Ancak konservatif duruşun da bir maliyeti var: nötr analistin belirttiği gibi, "teyit gelene kadar hiçbir şey yapma" yaklaşımı, teyit geldiğinde fiyatın muhtemelen zaten %10-15 yukarıda olacağı gerçeğini göz ardı ediyor; bu sıfır risk değil, farklı bir risk türü (fırsat maliyeti).

Sonuç: Hiçbir taraf diğerini çürütecek kadar baskın değil — temel tarafta geniş tabanlı kârlılık iyileşmesi ve ucuz çarpanlar somut ama TMS 29 belirsizliği ve tek çeyreklik nakit akışı sıçraması bunu teyitsiz bırakıyor; teknik tarafta ayı eğilimi net ama tükenme sinyalleri de mevcut. Bu denge, pozisyonu agresifçe büyütmeyi veya tasfiye etmeyi haklı çıkaracak kadar netleşmemiş durumda, dolayısıyla Hold kararı zorlama değil, kanıtın gerçekten dengeli olmasının sonucu.

Kararı değiştirecek sinyaller: (a) Yukarı yönde — 50 SMA'nın (~199,8 TL) hacimle teyitli kalıcı kırılması veya TTM serbest nakit akımının pozitife dönmesi/Q3 sıçramasının tekrarlanması → Overweight'e geçiş değerlendirilir. (b) Aşağı yönde — 50/200 SMA ölüm kesişiminin gerçekleşmesi VE aynı zamanda net döviz açığının daha da büyümesi veya USD/TRY'de ani sıçrama → Underweight'e geçiş değerlendirilir. Stop-loss 175,5 TL'de disiplinli şekilde korunmalı.

**Price Target**: 199.8

**Time Horizon**: 1-2 çeyrek (teyit bekleme dönemi)