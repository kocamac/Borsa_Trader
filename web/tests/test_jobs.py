import time

import pytest

from app.db import Database
from app.jobs import JobError, JobManager, clean_log_line, validate_date, validate_options, validate_ticker
from app import reports as rp


@pytest.fixture
def jm(cfg):
    db = Database(cfg.db_path)
    return JobManager(cfg, db, on_finish=lambda job: rp.scan(db, cfg.reports_dir))


def run_until_idle(jm, limit=15):
    end = time.time() + limit
    while time.time() < end:
        jm.tick()
        if not jm.active():
            return
        time.sleep(0.05)
    raise AssertionError("koşu bitmedi")


def test_input_validation():
    assert validate_ticker(" kchol.is ") == "KCHOL.IS"
    for bad in ("", "A B", "KCHOL; rm -rf /", "$(id)", "A" * 16, "../x", "KC\nHOL","a|b", "ü"):
        with pytest.raises(JobError):
            validate_ticker(bad)
    assert validate_date(None) and validate_date("2026-01-05") == "2026-01-05"
    for bad in ("2026-13-01", "yarin", "2999-01-01", "2026/01/05"):
        with pytest.raises(JobError):
            validate_date(bad)
    assert validate_options(None)["analysts"] == ["market", "news", "fundamentals"]
    assert validate_options({"analysts": ["news", "market"]})["analysts"] == ["market", "news"]
    for bad in ({"analysts": ["market; ls"]}, {"analysts": "market"}, {"model": "gpt"}, {"effort": "extreme"}):
        with pytest.raises(JobError):
            validate_options(bad)


def test_command_is_an_argument_list_without_a_shell(cfg, jm):
    cfg.fake_runner = False
    job = jm.enqueue("KCHOL.IS", "bist", "2026-12-09", {"model": "economy", "effort": "high", "refresh": True})
    cmd, env = jm.command(job)
    assert cmd == ["tradingagents", "--ticker", "KCHOL.IS", "--date", "2026-12-09", "--analysts", "market,news,fundamentals", "--save", "--no-show"]
    assert env["TRADINGAGENTS_QUICK_THINK_LLM"] == "claude-haiku-4-5" and env["TRADINGAGENTS_ANTHROPIC_EFFORT"] == "high"
    assert env["BORSA_MCP_REFRESH"] == "1" and "BORSA_MCP_DISABLED" not in env
    job2 = jm.enqueue("NVDA", "us", None, {"no_borsa": True, "refresh": True}, force=True)
    _, env2 = jm.command(job2)
    assert env2["BORSA_MCP_DISABLED"] == "1" and "BORSA_MCP_REFRESH" not in env2


def test_full_fake_run_produces_a_report_and_stages(jm, cfg):
    job = jm.enqueue("TEST.IS", "bist", None, None)
    assert job["status"] == "sirada"
    seen = set()
    end = time.time() + 15
    while time.time() < end and jm.active():
        jm.tick()
        v = jm.view(job["id"])
        seen |= {s["name"] for s in v["stages"] if s["state"] == "bitti"}
        time.sleep(0.03)
    done = jm.get(job["id"])
    assert done["status"] == "bitti" and done["exit_code"] == 0 and done["report_dir"].startswith("TEST.IS_")
    assert (cfg.reports_dir / done["report_dir"] / "complete_report.html").exists()
    assert {"Analistler", "Araştırma", "Trader"} <= seen
    final = jm.view(job["id"])
    assert all(s["state"] == "bitti" for s in final["stages"]) and final["elapsed"] >= 0
    assert any("Report saved" in l or "Analysis Complete" in l for l in final["log"])
    row = jm.db.one("SELECT * FROM reports WHERE dir=?", (done["report_dir"],))
    assert row["ticker"] == "TEST.IS" and row["quick_model"] == "sahte"


def test_only_one_runs_at_a_time_and_the_rest_queue_in_order(jm):
    ids = [jm.enqueue(f"T{i}.IS", "bist", None, None)["id"] for i in range(3)]
    jm.tick()
    assert [jm.get(i)["status"] for i in ids] == ["calisiyor", "sirada", "sirada"]
    jm.tick()
    assert sum(1 for i in ids if jm.get(i)["status"] == "calisiyor") == 1
    assert jm.view(ids[2])["position"] == 3
    run_until_idle(jm)
    assert [jm.get(i)["status"] for i in ids] == ["bitti"] * 3
    starts = [jm.get(i)["started_at"] for i in ids]
    assert starts == sorted(starts)


def test_queue_limit_and_daily_limit(jm):
    jm.db.set_setting("daily_limit", "50")
    for i in range(5):
        jm.enqueue(f"Q{i}.IS", "bist", None, None)
    with pytest.raises(JobError) as e:
        jm.enqueue("Q9.IS", "bist", None, None)
    assert e.value.code == "sira_dolu" and e.value.status == 429


def test_daily_limit_is_enforced_with_a_clear_message(jm):
    jm.db.set_setting("daily_limit", "2")
    jm.enqueue("D1.IS", "bist", None, None)
    jm.enqueue("D2.IS", "bist", None, None)
    with pytest.raises(JobError) as e:
        jm.enqueue("D3.IS", "bist", None, None)
    assert e.value.code == "gunluk_sinir" and "(2)" in e.value.message


def test_same_stock_same_day_needs_force(jm):
    jm.enqueue("DUP.IS", "bist", None, None)
    with pytest.raises(JobError) as e:
        jm.enqueue("DUP.IS", "bist", None, None)
    assert e.value.code == "bugun_var" and e.value.status == 409
    assert jm.enqueue("DUP.IS", "bist", None, None, force=True)["id"]
    jm.enqueue("DUP.IS", "bist", "2026-01-05", None)                  # başka analiz tarihi: sorun değil


def test_stop_a_running_job_kills_the_process_group(jm):
    job = jm.enqueue("SLOWX", "us", None, None)
    jm.tick()
    pid = jm.get(job["id"])["pid"]
    assert jm.get(job["id"])["status"] == "calisiyor" and pid
    stopped = jm.stop(job["id"])
    assert stopped["status"] == "durduruldu" and "durdurdu" in stopped["error"]
    import os
    with pytest.raises(ProcessLookupError):
        for _ in range(50):
            os.kill(pid, 0)
            time.sleep(0.05)
        os.kill(pid, 0)
    assert not jm.active() and jm.db.one("SELECT COUNT(*) n FROM reports")["n"] == 0
    with pytest.raises(JobError):
        jm.stop(job["id"])                                             # bitmiş koşu tekrar durdurulamaz


def test_stop_a_queued_job(jm):
    a = jm.enqueue("A1.IS", "bist", None, None)
    b = jm.enqueue("B1.IS", "bist", None, None)
    jm.tick()
    assert jm.stop(b["id"])["status"] == "durduruldu"
    run_until_idle(jm)
    assert jm.get(a["id"])["status"] == "bitti" and jm.get(b["id"])["status"] == "durduruldu"


def test_failed_run_reports_the_error_and_the_queue_goes_on(jm):
    bad = jm.enqueue("FAILX", "us", None, None)
    good = jm.enqueue("OKAY", "us", None, None)
    run_until_idle(jm)
    b = jm.get(bad["id"])
    assert b["status"] == "hata" and b["exit_code"] == 3 and "sahte koşucu başarısız" in b["error"]
    assert jm.get(good["id"])["status"] == "bitti"


def test_restart_marks_orphans_failed_and_a_new_manager_sees_the_history(cfg, jm):
    job = jm.enqueue("SLOWY", "us", None, None)
    jm.tick()
    pid = jm.get(job["id"])["pid"]
    # servis çöktü: yeni yönetici aynı veritabanını açar
    fresh = JobManager(cfg, Database(cfg.db_path))
    fresh.recover()
    row = fresh.get(job["id"])
    assert row["status"] == "hata" and "yeniden başladığı" in row["error"]
    import os
    for p in jm._procs.values():
        p.wait(timeout=5)                                              # öksüz süreç öldürüldü; zombiyi topla
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    jm._procs.clear()


def test_log_cleaning_drops_box_drawing_and_ansi():
    assert clean_log_line("╭──────╮") is None and clean_log_line("│   TradingAgents   │") is None
    assert clean_log_line("\x1b[32m✓ Ticker from --ticker: KCHOL.IS\x1b[0m") == "✓ Ticker from --ticker: KCHOL.IS"
    assert clean_log_line("   ") is None and clean_log_line("Vendor 'fred' not configured") == "Vendor 'fred' not configured"


def test_estimate_is_the_mean_of_recent_real_runs(jm, cfg):
    assert jm.estimate() is None
    import shutil
    from tests.conftest import SAMPLE

    shutil.copytree(SAMPLE, cfg.reports_dir / "KCHOL.IS_20261209_105751")
    rp.scan(jm.db, cfg.reports_dir)
    e = jm.estimate()
    assert e["runs"] == 1 and e["tokens_in"] == 178184 and e["seconds"] == 418
