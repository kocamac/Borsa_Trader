"""Mynet statement pages -> the server's common table (no network; pages are small hand-made samples)."""
import pytest

from providers import mynet_statements as ms


def _options_page(*values):
    opts = "".join(f'<option value="{v}">x</option>' for v in values)
    return f'<html><body><select id="i">{opts}</select></body></html>'


def _statement_page(rows):
    items = "".join(f'<li><strong>{k}</strong><span class="text-r">{v}</span></li>' for k, v in rows)
    return f'<html><body><div class="flex-list-1-col"><ul>{items}</ul></div></body></html>'


BASE = "https://finans.mynet.com/borsa/hisseler/abc-ornek/bilanco"


def test_turkish_numbers():
    assert ms.parse_tr_number("1.234.567,50") == 1234567.5
    assert ms.parse_tr_number("-4,5") == -4.5
    assert ms.parse_tr_number("56374000000") == 56374000000.0
    assert ms.parse_tr_number("2.224") == 2224.0          # thousands dot, as Mynet prints big whole numbers
    assert ms.parse_tr_number("12.345,00 TL") == 12345.0
    assert ms.parse_tr_number("n/a") is None
    assert ms.parse_tr_number("") is None


def test_period_options_prefer_consolidated_and_cap_at_eight():
    html = _options_page(
        f"{BASE}/2026-9/1/", f"{BASE}/2026-6/0/", f"{BASE}/2026-6/1/", f"{BASE}/2026-3/0/",
        f"{BASE}/2025-12/1/", f"{BASE}/2025-9/1/", f"{BASE}/2025-6/1/", f"{BASE}/2025-3/1/",
        f"{BASE}/2024-12/1/", f"{BASE}/2024-9/1/", "/borsa/hisseler/abc-ornek/bilanco/",
    )
    options = ms.parse_period_options(html)
    assert len(options) == 10                                   # the bare link without a period is ignored
    picked = ms.select_periods(options, "quarterly", 8)
    assert [(o.year, o.month) for o in picked] == [(2026, 9), (2026, 6), (2026, 3), (2025, 12),
                                                   (2025, 9), (2025, 6), (2025, 3), (2024, 12)]
    assert picked[1].consolidated is True and picked[1].url.endswith("/2026-6/1/")   # both listed: consolidated
    assert picked[2].consolidated is False                      # only stand-alone listed: that one
    assert [(o.year, o.month) for o in ms.select_periods(options, "annual", 5)] == [(2025, 12), (2024, 12)]
    assert len(ms.select_periods(options, "quarterly", 50)) == 8
    assert len(ms.select_periods(options, "quarterly", None)) == 5


def test_relative_option_urls_are_made_absolute():
    (o,) = ms.parse_period_options(_options_page("/borsa/hisseler/abc-ornek/bilanco/2026-9/1/"))
    assert o.url == "https://finans.mynet.com/borsa/hisseler/abc-ornek/bilanco/2026-9/1/"


def test_page_without_statement_content_is_none():
    assert ms.parse_rows("<html><body><div class='stock-list'></div></body></html>") is None
    assert ms.parse_rows(_statement_page([("Başlık", "yok")])) is None


def test_period_labels_match_the_primary_source():
    assert ms.period_label(2026, 9, True) == "2026Q3"
    assert ms.period_label(2025, 12, True) == "2025Q4"
    assert ms.period_label(2025, 12, False) == "2025"


BALANCE = [
    ("V  A  R  L  I  K  L  A  R", "0,00"),
    ("DÖNEN VARLIKLAR", "400,00"),
    ("Nakit ve Nakit Benzerleri", "50,00"),
    ("ARA TOPLAM", "390,00"),
    ("DURAN VARLIKLAR", "600,00"),
    ("TOPLAM VARLIKLAR", "1.000,00"),
    ("Uzun Vadeli Borçlanmalar", "120,00"),
    ("ARA TOPLAM", "10,00"),
    ("Ö Z K A Y N A K L A R", "300,00"),
    ("ANA ORTAKLIĞA AİT ÖZKAYNAKLAR", "250,00"),
    ("Net Dönem Karı/Zararı", "40,00"),
    ("Başka Bir Kalem", "7,00"),
]


def test_balance_rows_take_the_primary_names_and_keep_the_rest():
    rows = ms.parse_rows(_statement_page(BALANCE))
    out = ms.convert_rows(rows, "balance")
    assert out["TOPLAM VARLIKLAR"] == 1000.0
    assert out["Özkaynaklar"] == 300.0
    assert out["  Ana Ortaklığa Ait Özkaynaklar"] == 250.0
    assert out["  Finansal Borçlar"] == 120.0
    assert out["  Dönem Net Kar/Zararı"] == 40.0
    assert out["  Nakit ve Nakit Benzerleri"] == 50.0
    assert out["Başka Bir Kalem"] == 7.0                       # not mapped: kept under its own name
    assert out["ARA TOPLAM"] == 390.0 and out["ARA TOPLAM (2)"] == 10.0   # a repeated label is not lost
    assert not ms.is_bank_layout(rows, "balance")


INCOME = [
    ("KAR VEYA ZARAR KISMI", "0"),
    ("Hasılat", "1000"),
    ("Satışların Maliyeti (-)", "600"),
    ("BRÜT KAR/ZARAR", "400"),
    ("Genel Yönetim Giderleri (-)", "100"),
    ("Esas Faaliyetlerden Diğer Gelirler", "30"),
    ("Esas Faaliyetlerden Diğer Giderler (-)", "20"),
    ("Özkaynak Yöntemiyle Değerlenen Yatırımların Karlarından/Zararlarından Paylar", "15"),
    ("ESAS FAALİYET KARI/ZARARI", "325"),
    ("DÖNEM KARI/ZARARI", "200"),
    ("- Kontrol Gücü Olmayan Paylar", "80"),
    ("- Ana Ortaklık Payları", "120"),
    ("DÖNEM KARI/ZARARI", "0"),
]


def test_income_signs_and_derived_operating_profit():
    out = ms.convert_rows(ms.parse_rows(_statement_page(INCOME)), "income")
    assert out["Satış Gelirleri"] == 1000.0
    assert out["Satışların Maliyeti (-)"] == -600.0             # "(-)" rows are negative at İş Yatırım
    assert out["Genel Yönetim Giderleri (-)"] == -100.0
    assert out["Diğer Faaliyet Giderleri (-)"] == -20.0
    assert out["BRÜT KAR (ZARAR)"] == 400.0
    assert out["Ana Ortaklık Payları"] == 120.0
    assert out["DÖNEM KARI (ZARARI)"] == 200.0
    assert out["DÖNEM KARI/ZARARI (2)"] == 0.0
    # equity-method share (15) listed above the operating profit: the primary figure leaves it out
    assert out["FAALİYET KARI (ZARARI)"] == 310.0
    assert out["ESAS FAALİYET KARI/ZARARI"] == 325.0            # Mynet's own row stays, unmodified


def test_operating_profit_is_unchanged_without_an_equity_share():
    rows = [r for r in INCOME if not r[0].startswith("Özkaynak")]
    assert ms.convert_rows(ms.parse_rows(_statement_page(rows)), "income")["FAALİYET KARI (ZARARI)"] == 325.0


def test_equity_share_listed_after_the_operating_profit_is_not_subtracted():
    rows = [r for r in INCOME if not r[0].startswith("Özkaynak")]
    rows.insert(rows.index(("DÖNEM KARI/ZARARI", "200")), INCOME[7])
    assert ms.convert_rows(ms.parse_rows(_statement_page(rows)), "income")["FAALİYET KARI (ZARARI)"] == 325.0


def test_bank_layouts_are_recognised():
    bank_balance = ms.parse_rows(_statement_page([("AKTİF KALEMLER", "0,00"), ("AKTİF TOPLAMI", "9,00")]))
    bank_income = ms.parse_rows(_statement_page([("FAİZ GELİRLERİ", "1"), ("NET FAİZ GELİRİ/GİDERİ", "1")]))
    assert ms.is_bank_layout(bank_balance, "balance")
    assert ms.is_bank_layout(bank_income, "income")


def test_table_has_one_row_per_item_and_one_column_per_period():
    columns = {"2026Q3": {"TOPLAM VARLIKLAR": 3.0, "Yalnız Bu": 1.0}, "2026Q2": {"TOPLAM VARLIKLAR": 2.0}}
    table = ms.build_table(columns)
    assert table[0] == {"Kalem": "TOPLAM VARLIKLAR", "2026Q3": 3.0, "2026Q2": 2.0}
    assert table[1] == {"Kalem": "Yalnız Bu", "2026Q3": 1.0}


def test_reference_net_income_reads_either_naming():
    assert ms.reference_net_income([{"Kalem": "  Dönem Net Kar/Zararı", "2026Q3": "5", "2026Q2": 4.0}]) == {"2026Q3": 5.0, "2026Q2": 4.0}
    assert ms.reference_net_income([{"Kalem": "Net Dönem Karı/Zararı", "2026Q3": 1}]) == {"2026Q3": 1.0}
    assert ms.reference_net_income([{"Kalem": "Başka", "2026Q3": 1}]) == {}


def test_net_income_check_keeps_matching_columns_and_drops_the_rest():
    columns = {
        "2026Q3": {"Ana Ortaklık Payları": 120.0},
        "2025Q4": {"Ana Ortaklık Payları": 100.0},      # full-year column off by a constant factor (seen on Mynet)
        "2026Q2": {"DÖNEM KARI (ZARARI)": 60.0},         # no parent row: the total is compared
        "2026Q1": {"Ana Ortaklık Payları": 30.0},        # current year, nothing to compare with
    }
    reference = {"2026Q3": 120.0, "2025Q4": 124.3, "2026Q2": 60.1}
    kept, warnings = ms.check_net_income(columns, reference)
    assert list(kept) == ["2026Q3", "2026Q2"]
    assert len(warnings) == 2 and "2025Q4" in warnings[0] and "2026Q1" in warnings[1]
    assert ms.check_net_income({"2026Q3": {"Ana Ortaklık Payları": 120.0}}, {})[0] == {}


def test_an_earlier_years_quarter_is_not_held_to_the_balance_sheet_but_says_so():
    # restated comparatives: the balance sheet keeps the first-published figure, so the two never tie
    columns = {"2026Q3": {"Ana Ortaklık Payları": 120.0}, "2025Q3": {"Ana Ortaklık Payları": 90.0}}
    kept, warnings = ms.check_net_income(columns, {"2026Q3": 120.0, "2025Q3": 70.0})
    assert list(kept) == ["2026Q3", "2025Q3"]
    assert len(warnings) == 1 and "2025Q3" in warnings[0] and "doğrulanamaz" in warnings[0]
    # a full year is always held to it
    assert list(ms.check_net_income({"2025": {"Ana Ortaklık Payları": 90.0}, "2024": {"Ana Ortaklık Payları": 50.0}},
                                    {"2025": 90.0, "2024": 20.0})[0]) == ["2025"]
