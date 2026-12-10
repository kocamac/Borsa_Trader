# Upstream kaynakları ve değişiklik bildirimi

Bu depo, iki açık kaynak projenin değiştirilmiş kopyalarını içerir. Geçmişleri bu depoya taşınmamıştır;
her klasör, aşağıdaki upstream commit'ine göre değiştirilmiş anlık görüntüdür.

## TradingAgents (`TradingAgents/`)

- Upstream: <https://github.com/TauricResearch/TradingAgents> · Lisans: Apache-2.0 (`TradingAgents/LICENSE`)
- Temel alınan commit: `9fa1196fffbcfd9de5146d2dd2869df84ab99838` (4 Kasım 2026, "announce Trading-R1 official release", `0.7.x` hattı)
- Apache-2.0 §4(b) uyarınca değişiklik bildirimi — bu dosyalar upstream'e göre değiştirilmiş ya da eklenmiştir:
  - Borsa MCP veri satıcısı (BIST / `.IS` simgeleri): `tradingagents/dataflows/vendors/borsa_mcp.py`, `borsa_cache.py`
    (disk önbelleği, hata işaretleri), `borsa_summary.py` (hesaplanmış tablo özetleri); `dataflows/router.py` ve `agents/tools.py` bağlantıları.
  - Veri kapsamı kaydı ve tablosu: `tradingagents/dataflows/coverage.py`; raporda "Veri kapsamı" bölümü.
  - Tutarlılık denetimleri: `tradingagents/consistency.py`.
  - Skor kartı (sabit cetvelli puanlama düğümü, `scorecard.json`): `tradingagents/scorecard.py`, `graph/setup.py`, `agents/state.py`.
  - Rapor çıktıları: `tradingagents/report_html.py`, `reporting.py`; `usage.json` (belirteç kullanımı).
  - Türkiye makro verisi (TÜFE/ÜFE, kur, TCMB EVDS) ve KAP haber/bildirim işleme (satıcı içinde).
  - Mali tablo ikinci kaynağı (Mynet): tablo başına kaynak okuma (`borsa_mcp.py` `parse_response`), kaynağıyla birlikte
    saklanan kısa süreli (24 saat) önbellek kaydı (`borsa_cache.py`), karışık kaynak notu ve Yahoo nakit akışı için çeyreklik
    özet (`borsa_summary.py`), "ikinci kaynak" işareti (`coverage.py`, `consistency.py`, `scorecard.py`); testler `tests/test_borsa_mynet_source.py`.
  - CLI: `cli/guards.py` (koruma denetimleri), `cli/run.py`, `cli/main.py`, `cli/selections.py` (BIST varsayılanları);
    `cli/prompts.py` (konteynerde anahtar eksikse alt klasöre `.env` yazmak yerine kök `.env`'e yönlendiren hata).
  - `default_config.py` (yeni ayarlar), `pyproject.toml` (`mcp>=1.9,<2` bağımlılığı).
  - Testler: `tests/test_borsa_*.py`, `test_cli_guards.py`, `test_consistency.py`, `test_scorecard.py`, `test_faz2_5.py` ve ilgili düzeltmeler.
  - Bu depoya alınmayanlar: upstream'in `.env.example`, `.env.enterprise.example` ve `docker-compose.yml` dosyaları
    (tek yapılandırma dosyası kök `.env`, tek compose dosyası kök `docker-compose.yml`'dir).

## Borsa MCP (`borsa-mcp/`)

- Upstream: <https://github.com/saidsurucu/borsa-mcp> · Lisans: MIT, © 2025 saidsurucu (`borsa-mcp/LICENSE`)
- Temel alınan commit: `1a1e5ae2d91b74964a0d9a9e6bbddc871de46eba` ("Merge branch 'feature/tefas-portfolio-allocation'", 7 Ağustos 2026)
- Yerel değişiklikler (3 commit):
  - Mynet "hisseler" liste işaretlemesine tolerans; `get_news` sağlayıcı hatalarının yüzeye çıkarılması (`providers/mynet_provider.py`).
  - Senkron mali tablo çekimlerinin işçi iş parçacıklarında çalıştırılması; böylece `/health` uzun çekimlerde de yanıt verir (`providers/offload.py` ve ilgili sağlayıcılar).
  - Tüm senkron sağlayıcı çağrılarının (profil, kotasyon, fiyat, kur, fon, takvim) işçi iş parçacığında çalıştırılması; ilgili testler.
  - Mali tablo zinciri: borsapy (İş Yatırım) → Mynet (bilanço ve gelir tablosu) → Yahoo, birincil kaynak için süre bütçesi,
    tablo başına gerçek kaynak (`providers/statement_chain.py`, `providers/mynet_statements.py`, `providers/mynet_provider.py`
    `get_statement_table`, `borsa_client.py`, `providers/market_router.py`); testler `tests/test_mynet_statement*.py`, `tests/test_statement_chain.py`.
- Sürüm sabitlemeleri: `docker/borsa-mcp.Dockerfile` ve `docker/borsa-mcp.constraints.txt` (upstream `uv.lock`'tan).

## tradingview-screener (`docker/vendor/tradingview_screener-3.2.1.tar`)

- Kaynak: PyPI paketi `tradingview-screener` 3.2.1 (<https://pypi.org/project/tradingview-screener/>), değiştirilmeden arşivlenmiştir.
- Lisans: MIT. Arşiv, Borsa MCP imajına derleme sırasında açılır (`docker/borsa-mcp.Dockerfile`).

## Bu depoda özgün olanlar

Kök dosyalar (`docker-compose.yml`, `analiz.ps1`, `analiz.sh`, `.env.example`, belgeler), `web/` (FastAPI arayüzü) ve
`docker/` (Dockerfile'lar, sürüm sabitleri, test betikleri) — MIT, bkz. `LICENSE`.
