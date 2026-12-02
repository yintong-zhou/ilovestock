import io
import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from ilovestock import export
from ilovestock.config import load
from ilovestock.models import CriterionResult, Status, TickerAnalysis, TradePlan, Verdict
from ilovestock.plus import PlusRun

CFG = load(Path("does-not-exist.toml"))
NOW = datetime(2026, 10, 20, 15, 4)
RESULTS = [
    TickerAnalysis(
        "AAA",
        Verdict.NO_BUY,
        ["ROE: FAIL"],
        fundamental=[CriterionResult("ROE", Status.FAIL, 5.0, "> 15%", "a|b")],
        technical=[CriterionResult("SMA 200d", Status.PASS, 10.0, "> 9.00")],
        earnings=CriterionResult("Next earnings", Status.ND, None, "> 10 days"),
        plan=TradePlan(entry=10, stop=9, target=13, shares=20, binding="risk"),
        data_date=date(2026, 10, 19),
    ),
    TickerAnalysis("BBB", Verdict.NO_BUY, ["Data error: boom"], error="boom"),
]


def test_same_minute_export_preserves_each_profile(tmp_path):
    current = export.write_reports(RESULTS, ["json"], tmp_path, CFG, NOW)[0]
    original = current.read_text(encoding="utf-8")
    baseline = export.write_reports(
        RESULTS, ["json"], tmp_path, CFG, NOW, profile="baseline_course"
    )[0]
    run = PlusRun(NOW.date(), "1.0", "RISK_OFF", None, 0, 0, [], {}, [], [])
    improved = export.write_plus_reports(run, ["json"], tmp_path, NOW)[0]
    assert len({current, baseline, improved}) == 3
    assert current.read_text(encoding="utf-8") == original
    assert json.loads(baseline.read_text(encoding="utf-8"))["profile"] == "baseline_course"
    assert json.loads(improved.read_text(encoding="utf-8"))["profile"] == "improved"


def test_parse_formats():
    assert export.parse_formats("md, CSV,md") == ["md", "csv"]
    with pytest.raises(ValueError):
        export.parse_formats("md,pdf")
    with pytest.raises(ValueError):
        export.parse_formats(",")


def test_csv_reads_back_with_pandas():
    df = pd.read_csv(io.StringIO(export.to_csv(RESULTS, NOW)), comment="#")
    assert df["ticker"].tolist() == ["AAA", "BBB"]
    assert df.loc[0, "shares"] == 20 and df.loc[0, "ROE status"] == "FAIL"
    assert df.loc[0, "Next earnings status"] == "N/D"
    assert df.loc[1, "reasons"] == "Data error: boom"


def test_json_is_complete():
    doc = json.loads(export.to_json(RESULTS, CFG, NOW))
    assert doc["data_date"] == "2026-10-19"
    assert doc["config"]["risk_pct"] == 1.0
    assert doc["results"][0]["plan"]["shares"] == 20
    assert doc["results"][0]["fundamental"][0]["status"] == "FAIL"


def test_markdown_escapes_table_cells():
    md = export.to_markdown(RESULTS, CFG, NOW)
    assert "a\\|b" in md
    assert "## BBB: NO-BUY" in md and "Data error: boom" in md
    assert md.count(export.NOTICE) == 2  # top and bottom


def test_write_reports_layout(tmp_path):
    paths = export.write_reports(RESULTS, ["json", "md"], tmp_path, CFG, NOW)
    assert [p.relative_to(tmp_path).as_posix() for p in paths] == [
        "2026-10-20_1504/results.json",
        "2026-10-20_1504/report.md",
    ]


def test_json_never_contains_proxy_credentials():
    cfg = load(Path("does-not-exist.toml"), {"proxies": ["http://u:s3cret@h:8080"]})
    text = export.to_json(RESULTS, cfg, NOW)
    assert "s3cret" not in text and "proxies" not in json.loads(text)["config"]


def test_same_minute_runs_never_overwrite(tmp_path):
    first = export.write_reports(RESULTS, ["json"], tmp_path, CFG, NOW)
    second = export.write_reports(RESULTS, ["json"], tmp_path, CFG, NOW)
    assert first != second and all(p.exists() for p in first + second)


def test_same_minute_plus_runs_never_overwrite(tmp_path):
    run = PlusRun(NOW.date(), "1.0", "RISK_OFF", None, 0, 0, [], {}, [], [])
    first = export.write_plus_reports(run, ["json"], tmp_path, NOW)
    second = export.write_plus_reports(run, ["json"], tmp_path, NOW)
    assert first != second and all(p.exists() for p in first + second)
