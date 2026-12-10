"""Faz 2.5: partial fundamentals, sector note + context for a Yahoo overview, pay-group KAP notices,
which notices get read, nested-table KAP bodies, the coverage row, the sentiment warning."""

import pathlib

import pytest

from tests.test_borsa_mcp_vendor import META, _fresh_statement_cache, mcp  # noqa: F401
from tests.test_borsa_news import _list, _reset_notes  # noqa: F401
from tradingagents.dataflows import coverage
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.dataflows.vendors import borsa_cache, borsa_mcp as bm
from tradingagents.dataflows.vendors.borsa_mcp import ToolResult

FIX = pathlib.Path(__file__).parent / "fixtures" / "borsa_mcp"
GROUP = "***ISKUR ** ISCTR ** TIB ** ISBTR ** ISATR*** TÜRKİYE İŞ BANKASI A.Ş."
SEARCH_ISCTR = META + "## matches\nsymbol: ISCTR\nname: TÜRKİYE İŞ BANKASI A.Ş.\nmarket: bist\n"


@pytest.fixture(autouse=True)
def _cache_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(borsa_cache.DIR_ENV, str(tmp_path))
    monkeypatch.delenv(borsa_cache.REFRESH_ENV, raising=False)


# ------------------------------------------------------------ partial fundamentals

PROFILE = META + "## profile\nsymbol: THYAO\nname: THYAO\nsector: ULAŞTIRMA\nmarket_cap: 400000000000\n"
RATIOS = META + "symbol: THYAO\ncurrent_price: 300\n## valuation\npe_ratio: 2.9\npb_ratio: 0.4\nev_sales: 0.9\n"
QUOTE = META + "## data\nsymbol: THYAO\ncurrent_price: 301\nvolume: 1000\n"
SEARCH = META + "## matches\nsymbol: THYAO\nname: TÜRK HAVA YOLLARI A.O.\nmarket: bist\n"


def _by_tool(**answers):
    def reply(calls):
        tool = calls[0][0]
        a = answers.get(tool)
        if isinstance(a, Exception):
            raise a
        return ToolResult(a, False) if a is not None else ToolResult("error: not mocked", True)
    return reply


@pytest.mark.unit
def test_fundamentals_survive_a_failed_ratio_call_and_say_which_part_is_missing(mcp):
    mcp.reply = _by_tool(get_profile=PROFILE, get_financial_ratios=VendorUnavailableError("timed out after 90s"),
                         get_quote=QUOTE, search_symbol=SEARCH)
    out = bm.get_fundamentals("THYAO.IS", None)
    head = out.splitlines()[0]
    assert "eksik: oranlar" in head and "Sector: ULAŞTIRMA" in out and "Name: TÜRK HAVA YOLLARI A.O." in out
    assert "Price: 301 TRY" in out and "PE Ratio" not in out
    assert "alınamadı: oranlar" in out and "Güncel bağlam" in out


@pytest.mark.unit
def test_a_failed_profile_still_returns_ratios_and_quote(mcp):
    mcp.reply = _by_tool(get_profile=VendorUnavailableError("timed out"), get_financial_ratios=RATIOS,
                         get_quote=QUOTE, search_symbol=SEARCH)
    out = bm.get_fundamentals("THYAO.IS", None)
    assert "eksik: profil" in out.splitlines()[0] and "PE Ratio (TTM): 2.9" in out and "Sector:" not in out


@pytest.mark.unit
def test_all_parts_failing_is_an_outage_so_the_chain_falls_to_yahoo(mcp):
    bad = VendorUnavailableError("timed out")
    mcp.reply = _by_tool(get_profile=bad, get_financial_ratios=bad, get_quote=bad, search_symbol=bad)
    with pytest.raises(VendorUnavailableError):
        bm.get_fundamentals("THYAO.IS", None)


@pytest.mark.unit
def test_unknown_symbol_everywhere_is_no_data(mcp):
    mcp.reply = lambda calls: ToolResult("error: Invalid symbol XXXXQQ not found", True)
    with pytest.raises(NoMarketDataError):
        bm.get_fundamentals("XXXXQQ.IS", None)


@pytest.mark.unit
def test_a_failed_ratio_call_is_asked_once_not_again_for_a_while(mcp):
    mcp.reply = _by_tool(get_profile=PROFILE, get_financial_ratios=VendorUnavailableError("timed out"),
                         get_quote=QUOTE, search_symbol=SEARCH)
    bm.get_fundamentals("THYAO.IS", None)
    bm.get_fundamentals("THYAO.IS", None)
    ratio_calls = [c for call in mcp.calls for c in call if c[0] == "get_financial_ratios"]
    assert len(ratio_calls) == 1                                  # the second run read the failure marker


@pytest.mark.unit
def test_profile_and_ratios_get_the_long_allowance_and_the_quote_the_short_one(mcp):
    mcp.reply = _by_tool(get_profile=PROFILE, get_financial_ratios=RATIOS, get_quote=QUOTE, search_symbol=SEARCH)
    bm.get_fundamentals("THYAO.IS", None)
    by_tool = {c[0][0]: t for c, t in zip(mcp.calls, mcp.timeouts)}
    assert by_tool["get_profile"] == bm.PROFILE_TIMEOUT_SECONDS == 90
    assert by_tool["get_financial_ratios"] == bm.RATIOS_TIMEOUT_SECONDS == 120
    assert by_tool["get_quote"] is None


@pytest.mark.unit
def test_the_partial_overview_is_a_partial_row_in_the_coverage_table():
    coverage.reset()
    coverage.record("get_fundamentals", "borsa_mcp", coverage.ARRIVED, [("borsa_mcp", coverage.ARRIVED)],
                    detail="Borsa MCP (borsapy)", partial=["oranlar"])
    row = coverage.summary()[0]
    assert row["status"] == "geldi (kısmen)" and row["missing"] == ["oranlar"]


# ------------------------------------------- sector note + context behind a Yahoo overview

YAHOO = "# Company Fundamentals for ISCTR.IS\n\nName: Turkiye Is Bankasi A.S.\nSector: Financial Services\nMarket Cap: 450000000000\n"


@pytest.mark.unit
def test_a_yahoo_overview_gets_the_sector_note_and_the_context_block(mcp, monkeypatch):
    monkeypatch.setattr(bm, "_sector_of", lambda code: None)               # Borsa MCP's profile is not available
    monkeypatch.setattr(bm, "_fx_context", lambda: ["USD/TRY: 51.0 (kayıt tarihi 2026-12-08)"])
    monkeypatch.setattr(bm, "_macro_context_lines", lambda: ["Son TÜFE: yıllık %30,08"])
    out = bm.add_context_to_fallback("ISCTR.IS", YAHOO, "2026-12-09")
    assert out.startswith(YAHOO.rstrip()) and "Not (sektör: Financial Services)" in out
    assert "Güncel bağlam" in out and "USD/TRY: 51.0" in out and "Son TÜFE" in out


@pytest.mark.unit
def test_no_sector_means_no_note_but_the_block_stays(monkeypatch):
    monkeypatch.setattr(bm, "_sector_of", lambda code: None)
    monkeypatch.setattr(bm, "_fx_context", lambda: [])
    monkeypatch.setattr(bm, "_macro_context_lines", lambda: [])
    out = bm.add_context_to_fallback("ISCTR.IS", "# x\n\nName: A\nPrice: 1\n", "2026-12-09")
    assert "Not (sektör" not in out and "Güncel bağlam" in out


@pytest.mark.unit
def test_a_historical_run_gets_no_live_context(monkeypatch):
    monkeypatch.setattr(bm, "_sector_of", lambda code: pytest.fail("must not be asked"))
    assert bm.add_context_to_fallback("ISCTR.IS", YAHOO, "2020-01-03") == YAHOO


@pytest.mark.unit
def test_the_router_adds_the_context_when_yahoo_served_a_bist_overview(monkeypatch):
    from tradingagents.dataflows import router

    def borsa_down(*a, **k):
        raise VendorUnavailableError("down")

    monkeypatch.setitem(router.VENDOR_METHODS["get_fundamentals"], "borsa_mcp", borsa_down)
    monkeypatch.setitem(router.VENDOR_METHODS["get_fundamentals"], "yfinance", lambda *a, **k: YAHOO)
    monkeypatch.setattr(router, "add_borsa_context", lambda t, text, d=None: text + "\nBAĞLAM")
    monkeypatch.setattr(router, "get_vendor", lambda cat, method=None: "borsa_mcp,yfinance")
    assert router.route_to_vendor("get_fundamentals", "ISCTR.IS", "2026-12-09").endswith("BAĞLAM")
    assert "BAĞLAM" not in router.route_to_vendor("get_fundamentals", "NVDA", "2026-12-09")


# --------------------------------------------------------------- pay-group KAP notices

@pytest.mark.unit
def test_a_notice_naming_the_company_is_its_own_whatever_the_number_of_group_codes():
    codes = " ** ".join(["ISKUR", "ISCTR", "TIB", "ISBTR", "ISATR", "ISGSY", "ISMEN"])
    title = f"***{codes}*** TÜRKİYE İŞ BANKASI A.Ş. (İhraç Tavanına İlişkin Bildirim)"
    assert not bm._is_bulk(title, '["ISCTR"]', "TÜRKİYE İŞ BANKASI A.Ş.")
    assert bm._is_bulk(title, '["ISCTR"]', None)                      # without the name the old count rule applies
    mkk = "***" + " ** ".join(f"AB{i}XY" for i in range(8)) + "*** MERKEZİ KAYIT KURULUŞU A.Ş. (SPK İşlem Yasağı Nedeniyle Pay Duyurusu)"
    assert bm._is_bulk(mkk, '["ISCTR"]', "TÜRKİYE İŞ BANKASI A.Ş.")


@pytest.mark.unit
def test_issuer_matching_ignores_company_suffixes_and_case():
    assert bm._names_company("***KCHOL*** KOÇ HOLDİNG A.Ş. (Konu)", "Koç Holding A.Ş.")
    assert not bm._names_company("***KCHOL*** BORSA İSTANBUL A.Ş. (Konu)", "KOÇ HOLDİNG A.Ş.")
    assert not bm._names_company("***KCHOL*** KOÇ HOLDİNG A.Ş. (Konu)", None)


def _rows():
    kinds = [("Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren)", "09 Ara 2026 10:34"),
             ("Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren)", "08 Ara 2026 10:31"),
             ("İhraç Tavanına İlişkin Bildirim", "07 Ara 2026 18:19"),
             ("Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren)", "07 Ara 2026 17:33"),
             ("İhraç Tavanına İlişkin Bildirim", "04 Ara 2026 18:05")]
    rows = [(f"n{i}", f"{GROUP} (Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren))" if "Faiz" in k
             else f"{GROUP} ({k})", d, '["ISCTR"]') for i, (k, d) in enumerate(kinds, 1)]
    rows.append(("n6", "***ISKUR ** ISCTR ** TIB ** ISBTR ** ISATR*** KAMUYU AYDINLATMA PLATFORMU (Pay Alım Satım Bildirimi)",
                 "02 Ara 2026 15:14", '["ISCTR"]'))
    return rows


@pytest.mark.unit
def test_the_share_trade_notice_is_read_before_a_fifth_coupon_notice(mcp):
    def reply(calls):
        return ToolResult(SEARCH_ISCTR, False) if calls[0][0] == "search_symbol" else ToolResult(_list(_rows()), False)
    mcp.reply = reply
    mcp.detail = ToolResult(pathlib.Path(FIX / "kap_ihrac_tavani.txt").read_text(encoding="utf-8"), False)
    out = bm.get_news("ISCTR.IS", "2026-12-01", "2026-12-09")
    assert "n6" in mcp.detail_calls                                # the 12-02 notice that used to stay unread
    assert len(mcp.detail_calls) == 5 and mcp.detail_calls[0] in ("n3", "n6")   # newest of each kind first, routine kinds last
    assert "Toplu duyuru" not in out                               # none of these is a bulletin
    assert "Pay Alım Satım Bildirimi" in out


# --------------------------------------------------------- nested-table KAP bodies

@pytest.mark.unit
def test_nested_label_value_tables_are_read_as_pairs():
    text = bm._clean_kap_detail((FIX / "kap_ihrac_tavani.txt").read_text(encoding="utf-8"))
    assert "Özet Bilgi: Yurtiçi Sermaye Benzeri Borçlanma Aracı İhracı SPK Onayı" in text
    assert "İhraç Tavanı Tutarı: 30.000.000.000" in text and "SPK Onay Tarihi: 03.12.2026" in text
    assert "Düzeltme" not in text and "---" not in text            # 'Hayır' flags and scaffolding dropped


@pytest.mark.unit
def test_a_coupon_notice_keeps_its_terms_and_drops_the_payment_schedule():
    text = bm._clean_kap_detail((FIX / "kap_faiz_plani.txt").read_text(encoding="utf-8"), limit=3000)
    assert "Vade Tarihi: 06.06.2029" in text and "Faiz Oranı Türü: Değişken" in text and "ISIN Kodu: TRSTISB62911" in text
    assert "Bildirim Konusu: Kupon Ödemesi" in text
    assert "55.212.799,95" not in text and "Ödeme/itfa planı satırları atlandı" in text


# ---------------------------------------------------------------- coverage row, warning

@pytest.mark.unit
def test_cached_and_live_calls_of_one_source_read_as_one_phrase():
    from tradingagents.dataflows.coverage import _merge_details
    out = _merge_details(["Borsa MCP (mynet, önbellek 2026-12-09) + Yahoo", "Borsa MCP (mynet) + Yahoo"])
    assert out == ["Borsa MCP (mynet, önbellek 2026-12-09 ve canlı) + Yahoo"]
    assert _merge_details(["Borsa MCP (isyatirim, önbellek 2026-12-09)"]) == ["Borsa MCP (isyatirim, önbellek 2026-12-09)"]
    assert _merge_details(["Borsa MCP (tcmb)", "FRED"]) == ["Borsa MCP (tcmb)", "FRED"]


@pytest.mark.unit
def test_sentiment_on_a_bist_symbol_is_warned_about_not_blocked():
    from cli.run import sentiment_warning
    assert "BIST için duyarlılık verisi genelde yok" in sentiment_warning("ISCTR.IS", ["market", "social"])
    assert sentiment_warning("ISCTR.IS", ["market", "news"]) is None
    assert sentiment_warning("NVDA", ["market", "social"]) is None


@pytest.mark.unit
def test_live_coverage_file_is_written_after_each_call(tmp_path, monkeypatch):
    import json
    from tradingagents.dataflows import coverage

    target = tmp_path / "live.json"
    coverage.reset()
    monkeypatch.setenv(coverage.LIVE_FILE_ENV, str(target))
    coverage.record("get_balance_sheet", "yfinance", coverage.ARRIVED, [("borsa_mcp", "fail"), ("yfinance", "ok")])
    rows = json.loads(target.read_text(encoding="utf-8"))
    assert any(r["item"] == "Bilanço" for r in rows)
    monkeypatch.setenv(coverage.LIVE_FILE_ENV, str(tmp_path / "no" / "such" / "x.json"))
    coverage.record("get_stock_data", "yfinance", coverage.ARRIVED, [])        # unwritable path: no exception
    coverage.reset()
