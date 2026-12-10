"""Rapor klasöründen sorgulanabilir tablolar: skor boyutları, kanıtlar, bölüm metinleri, ölçüler (+ tam metin arama).

Dosyalar asıl kaynaktır: bu tablolar silinse de `reports.scan` ile klasörlerden aynen yeniden kurulur.
Ölçüler yalnız güvenilir kaynaklardan gelir (skor kartı kanıtlarındaki "etiket: değer" satırları, veri kapsamı,
usage.json, skor kartı alanları, trader/decision alanları). LLM'in serbest metninden sayı ayıklanmaz."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path

from markupsafe import Markup

from . import textutil

SECTION_RE = re.compile(r"^\d+_(?P<group>[a-z_]+)$")
_NUM = re.compile(r"""^(?P<pre>[%₺$€]?)\s*(?P<num>-?\d{1,3}(?:\.\d{3})+(?:,\d+)?|-?\d+(?:,\d+)?|-?\d+\.\d+)\s*(?P<post>%?)\s*(?P<unit>[A-Za-zÇĞİÖŞÜçğıöşü₺$€/]{0,8})$""")
_LABEL = re.compile(r"^(?P<label>[^:\n]{2,60}):\s*(?P<value>[^:\n]{1,40})$")
COVERAGE_CODE = {"asil": 2, "yedek": 1, "yok": 0}


def parse_tr_number(text: str) -> float | None:
    """Türkçe sayı biçimi: 25,2 · 1.234,5 · %3,75 · 1.234.567. Yalnız tam eşleşen metin okunur; aksi halde None."""
    m = _NUM.match((text or "").strip())
    if not m:
        return None
    n = m["num"]
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?", n):
        n = n.replace(".", "")
    n = n.replace(",", ".")
    try:
        return float(n)
    except ValueError:
        return None


def parse_label_value(text: str) -> tuple[str, float, str] | None:
    """'F/K (TTM): 25,2' -> ('F/K (TTM)', 25.2, '25,2'); sayısal olmayan değer ya da cümle -> None."""
    m = _LABEL.match((text or "").strip())
    if not m:
        return None
    val = parse_tr_number(m["value"])
    if val is None:
        return None
    return m["label"].strip(), val, m["value"].strip()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def parse_sections(path: Path) -> list[dict]:
    out = []
    for sub in sorted(p for p in path.iterdir() if p.is_dir()) if path.is_dir() else []:
        m = SECTION_RE.match(sub.name)
        if not m:
            continue
        for f in sorted(sub.glob("*.md")):
            text = _read(f).strip()
            if not text:
                continue
            head = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("#")), "")
            out.append({"section": f"{m['group']}/{f.stem}", "title": head or f.stem, "body": text, "chars": len(text)})
    return out


def extract(path: Path, meta: dict, card: dict | None, coverage: list[dict], usage: dict) -> dict:
    """Bir raporun alt tablo satırları. `meta`: reports.parse_report çıktısı."""
    dims, evid, metrics = [], [], {}

    def metric(key, value, raw, source):
        if value is None or key in metrics:
            return
        metrics[key] = (float(value), raw, source)

    for d in (card or {}).get("dimensions") or []:
        dims.append({"key": d.get("key"), "title": d.get("title"), "weight": d.get("weight"),
                     "effective_weight": d.get("effective_weight"), "score": d.get("score"),
                     "assessable": 1 if d.get("assessable") else 0, "contribution": d.get("contribution"),
                     "rationale": d.get("rationale")})
        for i, e in enumerate(d.get("evidence") or []):
            evid.append({"dim_key": d.get("key"), "seq": i, "text": e.get("text"), "source": e.get("source"),
                         "verified": 1 if e.get("verified") else 0})
            lv = parse_label_value(e.get("text") or "")
            if lv:
                metric(lv[0], lv[1], lv[2], f"kanıt:{d.get('key')}")
    if card:
        for k in ("total", "uncertainty", "statement_age_days"):
            if isinstance(card.get(k), (int, float)):
                metric(f"skor:{k}", card[k], str(card[k]), "skor kartı")
    for r in coverage:
        st = r["status"]
        code = 0 if st.startswith(("yok", "ulaşılamadı")) else 1 if ("yedek" in st or "yedeği" in r["source"]) else 2
        metric(f"kapsam:{r['item']}", code, st, "kapsam")
    for k in ("tokens_in", "tokens_out", "llm_calls", "tool_calls", "seconds"):
        if isinstance(usage.get(k), (int, float)):
            metric(f"kosu:{k}", usage[k], str(usage[k]), "usage.json")
    for k, label in (("entry", "giris_fiyati"), ("target", "hedef_fiyat"), ("stop", "stop_fiyati")):
        metric(f"fiyat:{label}", meta.get(k), str(meta.get(k)), "rapor alanı")
    return {"dims": dims, "evidence": evid, "sections": parse_sections(path),
            "metrics": [{"key": k, "value": v[0], "raw": v[1], "source": v[2]} for k, v in metrics.items()]}


# ------------------------------------------------------------------ yazma
def store(conn, dirname: str, ex: dict, fts: bool) -> None:
    """Tek rapora ait alt satırları siler ve yeniden yazar (çift kayıt olmaz); çağıranın işlemi içinde çalışır."""
    for t in ("score_dimensions", "score_evidence", "report_sections", "report_metrics"):
        conn.execute(f"DELETE FROM {t} WHERE dir=?", (dirname,))
    if fts:
        conn.execute("DELETE FROM sections_fts WHERE dir=?", (dirname,))
    conn.executemany("INSERT INTO score_dimensions(dir,key,title,weight,effective_weight,score,assessable,contribution,rationale) "
                     "VALUES(?,?,?,?,?,?,?,?,?)",
                     [(dirname, d["key"], d["title"], d["weight"], d["effective_weight"], d["score"], d["assessable"],
                       d["contribution"], d["rationale"]) for d in ex["dims"]])
    conn.executemany("INSERT INTO score_evidence(dir,dim_key,seq,text,source,verified) VALUES(?,?,?,?,?,?)",
                     [(dirname, e["dim_key"], e["seq"], e["text"], e["source"], e["verified"]) for e in ex["evidence"]])
    conn.executemany("INSERT INTO report_sections(dir,section,title,body,chars) VALUES(?,?,?,?,?)",
                     [(dirname, s["section"], s["title"], s["body"], s["chars"]) for s in ex["sections"]])
    conn.executemany("INSERT INTO report_metrics(dir,key,value,raw,source) VALUES(?,?,?,?,?)",
                     [(dirname, m["key"], m["value"], m["raw"], m["source"]) for m in ex["metrics"]])
    if fts:
        conn.executemany("INSERT INTO sections_fts(dir,section,body) VALUES(?,?,?)",
                         [(dirname, s["section"], textutil.fold(s["body"])) for s in ex["sections"]])


def drop(conn, dirname: str, fts: bool) -> None:
    for t in ("score_dimensions", "score_evidence", "report_sections", "report_metrics"):
        conn.execute(f"DELETE FROM {t} WHERE dir=?", (dirname,))
    if fts:
        conn.execute("DELETE FROM sections_fts WHERE dir=?", (dirname,))


# ------------------------------------------------------------------ okuma
def _terms(q: str) -> list[str]:
    return [t for t in re.findall(r"[0-9a-z]+", textutil.fold(q)) if t][:8]


def _fold_keep(text: str) -> str:
    """textutil.fold ile aynı harf eşlemesi, ama boşlukları kırpmaz (indeksler özgün metinle hizalı kalır)."""
    return text.translate(textutil._FOLD).lower()


def _snippet(body: str, terms: list[str]) -> Markup:
    folded = _fold_keep(body)
    idx = [folded.find(t) for t in terms if folded.find(t) >= 0]
    pos = max(0, (min(idx) if idx else 0) - 60)
    raw = body[pos:pos + 160].replace("\n", " ")
    folded_raw = _fold_keep(raw)
    if len(folded_raw) != len(raw):                    # katlama uzunluğu değiştirirse (olmamalı) işaretlemeden dön
        return Markup(escape(raw))
    marks = sorted({(m.start(), m.end()) for t in terms for m in re.finditer(re.escape(t), folded_raw)})
    out, last = [], 0
    for s, e in marks:
        if s < last:
            continue
        out += [escape(raw[last:s]), "<mark>", escape(raw[s:e]), "</mark>"]
        last = e
    out.append(escape(raw[last:]))
    return Markup(("… " if pos else "") + "".join(out) + " …")


def search(db, q: str, limit: int = 40) -> list[dict]:
    """Bölüm metinlerinde arama (Türkçe harf/büyük-küçük duyarsız). FTS5 varsa onu, yoksa LIKE kullanır; arayüz aynıdır."""
    terms = _terms(q)
    if not terms:
        return []
    if db.fts:
        match = " ".join(f'"{t}"' for t in terms)
        rows = db.all("SELECT s.dir, s.section, s.title, s.body, r.ticker, r.created_at FROM sections_fts f "
                      "JOIN reports r ON r.dir=f.dir JOIN report_sections s ON s.dir=f.dir AND s.section=f.section "
                      "WHERE sections_fts MATCH ? AND r.hidden=0 ORDER BY r.created_at DESC, s.section LIMIT ?", (match, limit))
    else:
        where = " AND ".join("lower(s.body) LIKE ?" for _ in terms)
        rows = db.all("SELECT s.dir, s.section, s.title, s.body, r.ticker, r.created_at FROM report_sections s JOIN reports r ON r.dir=s.dir "
                      f"WHERE r.hidden=0 AND ({where}) ORDER BY r.created_at DESC, s.section LIMIT ?",
                      [f"%{t}%" for t in terms] + [limit * 3])
    out = []
    for r in rows:
        if not db.fts and not all(t in textutil.fold(r["body"]) for t in terms):
            continue
        out.append({"dir": r["dir"], "section": r["section"], "title": r["title"], "ticker": r["ticker"],
                    "created_at": r["created_at"], "snippet": _snippet(r["body"], terms)})
        if len(out) >= limit:
            break
    return out
def dim_scores(db, dirs: list[str]) -> dict[str, dict]:
    """{dir: {dim_key: satır}}"""
    if not dirs:
        return {}
    qs = ",".join("?" for _ in dirs)
    out: dict[str, dict] = {d: {} for d in dirs}
    for r in db.all(f"SELECT * FROM score_dimensions WHERE dir IN ({qs}) ORDER BY rowid", dirs):
        out[r["dir"]][r["key"]] = dict(r)
    return out


def metrics_of(db, dirname: str) -> dict[str, dict]:
    return {r["key"]: dict(r) for r in db.all("SELECT * FROM report_metrics WHERE dir=? ORDER BY key", (dirname,))}


def sections_of(db, dirname: str) -> dict[str, dict]:
    return {r["section"]: dict(r) for r in db.all("SELECT * FROM report_sections WHERE dir=? ORDER BY section", (dirname,))}


def latest_per_ticker(db, market: str | None = None) -> list[dict]:
    """Her hissenin gizli olmayan SON koşusu (reports satırı)."""
    sql = ("SELECT r.* FROM reports r WHERE r.hidden=0 AND r.created_at=(SELECT MAX(created_at) FROM reports x "
           "WHERE x.ticker=r.ticker AND x.hidden=0)")
    params: list = []
    if market in ("bist", "us"):
        sql += " AND r.market=?"
        params.append(market)
    return [dict(r) for r in db.all(sql + " ORDER BY r.ticker", params)]


TABLE_SORTS = {"ticker", "analysis_date", "rating", "sc_total", "sc_band", "sc_conf", "sc_uncertainty", "age"}


def build_table(db, market: str | None = None, sort: str = "ticker", desc: bool = False) -> tuple[list[dict], list[dict]]:
    """Hisseler arası tablo: her hissenin son koşusu. Dönüş: (boyut sütunları [{key,title}], satırlar).
    Sıralama `sort` = ana alanlar ya da `dim:<anahtar>`; değeri olmayanlar (skor yok) her zaman sonda."""
    runs = latest_per_ticker(db, market)
    scores = dim_scores(db, [r["dir"] for r in runs])
    ages = {r["dir"]: r["value"] for r in db.all("SELECT dir, value FROM report_metrics WHERE key='skor:statement_age_days'")}
    cols: dict[str, str] = {}
    rows = []
    for r in runs:
        dims = scores.get(r["dir"], {})
        for k, d in dims.items():
            cols.setdefault(k, d["title"] or k)
        r["dims"] = {k: d["score"] for k, d in dims.items() if d["assessable"]}
        r["dim_rows"] = dims
        r["age"] = int(ages[r["dir"]]) if r["dir"] in ages else None
        r["has_card"] = r["sc_total"] is not None
        rows.append(r)

    def keyfn(r):
        if sort.startswith("dim:"):
            v = r["dims"].get(sort[4:])
        elif sort in TABLE_SORTS:
            v = r.get(sort)
        else:
            v = r.get("ticker")
        return v

    have = [r for r in rows if keyfn(r) is not None]
    none = [r for r in rows if keyfn(r) is None]
    have.sort(key=lambda r: (str(keyfn(r)).lower() if isinstance(keyfn(r), str) else keyfn(r), r["ticker"]), reverse=desc)
    return [{"key": k, "title": t} for k, t in cols.items()], have + none
