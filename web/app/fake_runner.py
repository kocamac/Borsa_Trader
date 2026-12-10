"""Sahte koşucu (WEB_FAKE_RUNNER=1): gerçek CLI'nin yerine geçer, LLM çağırmaz.

Gerçek bir rapor klasörünü kopyalar ve aşama dosyalarını CLI gibi sırayla yazar. Hisse kodu "FAIL" ile
başlarsa hata verir, "SLOW" ile başlarsa uzun bekler (durdurma testleri için).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

STAGE_FILES = ["market_report.md", "sentiment_report.md", "news_report.md", "fundamentals_report.md",
               "investment_plan.md", "trader_investment_plan.md", "final_trade_decision.md"]
ANALYST_FILE = {"market": "market_report.md", "social": "sentiment_report.md", "news": "news_report.md",
                "fundamentals": "fundamentals_report.md"}


def pick_source(reports: Path, explicit: str | None) -> Path | None:
    if explicit and Path(explicit).is_dir():
        return Path(explicit)
    def real(p: Path) -> bool:
        try:
            return (p / "complete_report.md").exists() and '"fake"' not in (p / "usage.json").read_text(encoding="utf-8")
        except OSError:
            return (p / "complete_report.md").exists()

    dirs = sorted((p for p in reports.glob("*_*_*") if p.is_dir() and real(p)), key=lambda p: p.name) if reports.is_dir() else []
    return dirs[-1] if dirs else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--analysts", default="market,news,fundamentals")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--no-show", action="store_true")
    a = ap.parse_args(argv)
    data = Path(os.environ.get("WEB_DATA_DIR") or "/home/appuser/.tradingagents")
    delay = float(os.environ.get("WEB_FAKE_DELAY") or 0.4)
    run_dir = data / "logs" / a.ticker / a.date
    stage_dir = run_dir / "reports"
    stage_dir.mkdir(parents=True, exist_ok=True)
    log = run_dir / "message_tool.log"
    print(f"Sahte koşucu: {a.ticker} {a.date} analistler={a.analysts}", flush=True)

    def tick(text):
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%H:%M:%S} [Tool Call] {text}\n")
        print(text, flush=True)

    if a.ticker.startswith("SLOW"):
        time.sleep(120)
    if a.ticker.startswith("FAIL"):
        print("Hata: sahte koşucu başarısız oldu", file=sys.stderr, flush=True)
        return 3
    for key in a.analysts.split(","):
        tick(f"get_data({key})")
        time.sleep(delay)
        (stage_dir / ANALYST_FILE.get(key, "market_report.md")).write_text(f"{key} raporu (sahte)\n", encoding="utf-8")
    for name in ("investment_plan.md", "trader_investment_plan.md", "final_trade_decision.md"):
        tick(f"aşama: {name}")
        time.sleep(delay)
        (stage_dir / name).write_text("sahte\n", encoding="utf-8")
    reports = data / "logs" / "reports"
    src = pick_source(reports, os.environ.get("WEB_FAKE_SOURCE"))
    if src is None:
        print("Hata: kopyalanacak örnek rapor yok", file=sys.stderr, flush=True)
        return 4
    out = reports / f"{a.ticker}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}"
    shutil.copytree(src, out)
    try:
        old = json.loads((src / "usage.json").read_text(encoding="utf-8")).get("ticker") or src.name.rsplit("_", 2)[0]
    except (OSError, ValueError):
        old = src.name.rsplit("_", 2)[0]
    for p in list(out.rglob("*.md")) + list(out.rglob("*.html")):
        text = p.read_text(encoding="utf-8").replace(old, a.ticker)
        p.write_text(text, encoding="utf-8")
    usage_path = out / "usage.json"
    try:
        usage = json.loads(usage_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        usage = {}
    usage.update({"ticker": a.ticker, "analysis_date": a.date, "fake": True, "quick_think_llm": "sahte", "deep_think_llm": "sahte"})
    usage_path.write_text(json.dumps(usage, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nAnalysis Complete!\n\n✓ Report saved to: \n" + str(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
