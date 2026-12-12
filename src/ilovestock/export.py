"""Report files: Markdown, CSV, JSON. Every file carries data date, sources and disclaimer."""

import csv
import dataclasses
import io
import json
from datetime import datetime
from pathlib import Path

from ilovestock.config import Config
from ilovestock.models import DISCLAIMER, TickerAnalysis
from ilovestock.plus import PlusRun
from ilovestock.report import plan_lines

FORMATS = {"md": "report.md", "csv": "results.csv", "json": "results.json"}
SOURCES = [
    "Fundamentals: Finviz (finviz lib, unofficial scraping), Yahoo Finance as per-field fallback",
    "Prices, dividend history, quarterly financials, S&P 500 (^GSPC): Yahoo Finance (yfinance),"
    " end of day",
]
NOTICE = f"{DISCLAIMER} Recheck entry and stop on the live price before trading."


def parse_formats(text: str) -> list[str]:
    """'md,csv' -> ['md', 'csv']. Unknown format -> ValueError."""
    formats = [f.strip().lower() for f in text.split(",") if f.strip()]
    unknown = [f for f in formats if f not in FORMATS]
    if unknown or not formats:
        raise ValueError(f"unknown export format {unknown or text!r}: use {', '.join(FORMATS)}")
    return list(dict.fromkeys(formats))


def data_date(results: list[TickerAnalysis]) -> str:
    dates = [r.data_date for r in results if r.data_date]
    if not dates:
        return "N/D"
    first, last = min(dates), max(dates)
    return str(last) if first == last else f"{first} – {last}"


def to_json(results: list[TickerAnalysis], cfg: Config, now: datetime) -> str:
    doc = {
        "disclaimer": NOTICE,
        "generated_at": now.isoformat(timespec="seconds"),
        "data_date": data_date(results),
        "sources": SOURCES,
        # proxies are left out: their URLs may hold credentials and reports get shared
        "config": {k: v for k, v in dataclasses.asdict(cfg).items() if k != "proxies"},
        "results": [dataclasses.asdict(r) for r in results],
    }
    return json.dumps(doc, indent=2, default=str, ensure_ascii=False)


def to_csv(results: list[TickerAnalysis], now: datetime) -> str:
    """One row per ticker. Header lines start with '#' (pandas: read_csv(comment='#'))."""
    criteria = list(
        dict.fromkeys(
            c.name for r in results for c in [*r.fundamental, *r.technical, r.earnings] if c
        )
    )
    buf = io.StringIO()
    buf.write(f"# {NOTICE}\n")
    buf.write(f"# generated_at: {now:%Y-%m-%d %H:%M}; data_date: {data_date(results)}\n")
    buf.write(f"# sources: {' | '.join(SOURCES)}\n")
    w = csv.writer(buf, lineterminator="\n")
    plan_cols = ["entry", "stop", "target", "shares", "binding", "position_value", "effective_risk"]
    if any(r.plan and r.plan.setup_date for r in results):
        plan_cols.append("setup_date")
    w.writerow(
        ["ticker", "verdict", "data_date", *plan_cols, "plan_discarded", "reasons"]
        + [f"{name} {part}" for name in criteria for part in ("status", "value")]
    )
    for r in results:
        p = r.plan
        by_name = {c.name: c for c in [*r.fundamental, *r.technical, r.earnings] if c}
        cells = []
        for name in criteria:
            c = by_name.get(name)
            cells += [c.status if c else "", "" if c is None or c.value is None else c.value]
        w.writerow(
            [r.ticker, r.verdict, r.data_date or ""]
            + [getattr(p, col) if p else "" for col in plan_cols]
            + [(p.discarded or "") if p else "", "; ".join(r.reasons)]
            + cells
        )
    return buf.getvalue()


def _md(text) -> str:
    return "N/D" if text is None else str(text).replace("|", "\\|").replace("\n", "<br>")


def to_markdown(results: list[TickerAnalysis], cfg: Config, now: datetime) -> str:
    out = [
        "# ilovestock report",
        "",
        f"> [!WARNING]\n> {NOTICE}",
        "",
        f"- Generated: {now:%Y-%m-%d %H:%M}",
        f"- Data as of: {data_date(results)}",
        *[f"- Source: {s}" for s in SOURCES],
        f"- Portfolio: capital {cfg.capital:,.0f}, risk {cfg.risk_pct:g}% per trade, "
        f"max position {cfg.max_position_pct:g}%, take profit {cfg.r_multiple:g}R, "
        f"entry {cfg.entry_mode}, growth {cfg.growth_basis}",
        "",
        "## Summary",
        "",
        "| Ticker | Verdict | Entry | Stop | Target | Shares | FAIL / N/D criteria |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        p = r.plan
        cols = [p.entry, p.stop, p.target, p.shares] if p else [None] * 4
        out.append(
            "| "
            + " | ".join(_md(x) for x in [r.ticker, r.verdict, *cols, "<br>".join(r.reasons)])
            + " |"
        )
    for r in results:
        out += ["", f"## {r.ticker}: {r.verdict} (data as of {r.data_date or 'N/D'})", ""]
        if r.error:
            out.append(f"Data error: {_md(r.error)}")
            continue
        for title, items in (
            ("Fundamental", [*r.fundamental, r.earnings]),
            ("Technical", r.technical),
        ):
            out += [
                f"### {title}",
                "",
                "| Criterion | Value | Threshold | Status | Note |",
                "|---|---|---|---|---|",
            ]
            out += [
                f"| {_md(c.name)} | {_md(c.value)} | {_md(c.threshold)} | {c.status} | "
                f"{_md(c.note)} |"
                for c in items
                if c
            ]
            out.append("")
        if r.plan:
            out += ["### Trade plan", "", *[f"- {line}" for line in plan_lines(r.plan)]]
    out += ["", "---", "", f"*{NOTICE}*", ""]
    return "\n".join(out)


def _new_dir(out_dir: Path, name: str) -> Path:
    """A folder no earlier run used: two runs in the same minute get name, name_2, ..."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        run_dir = out_dir / (name if n == 1 else f"{name}_{n}")
        try:
            run_dir.mkdir()
            return run_dir
        except FileExistsError:
            continue
    raise FileExistsError(f"{out_dir / name}: too many runs in the same minute")


def write_reports(
    results: list[TickerAnalysis],
    formats: list[str],
    out_dir: Path,
    cfg: Config,
    now: datetime,
    *,
    profile: str = "current",
) -> list[Path]:
    """Write the selected formats and return their paths."""
    suffix = "" if profile == "current" else f"-{profile}"
    run_dir = _new_dir(out_dir, f"{now:%Y-%m-%d_%H%M}{suffix}")
    render = {
        "md": lambda: to_markdown(results, cfg, now),
        "csv": lambda: to_csv(results, now),
        "json": lambda: to_json(results, cfg, now),
    }
    paths = []
    for fmt in formats:
        path = run_dir / FORMATS[fmt]
        rendered = render[fmt]()
        if profile != "current":
            if fmt == "json":
                rendered = json.dumps({"profile": profile, **json.loads(rendered)}, indent=2)
            else:
                rendered = f"# Strategy: {profile}\n{rendered}"
        path.write_text(rendered, encoding="utf-8")
        paths.append(path)
    return paths


def plus_sources(run: PlusRun, *, finviz_import: bool = False) -> list[str]:
    sources = ["Yahoo Finance: prices, benchmark, exchange rate, classification and estimates"]
    if run.fundamentals_source == "sec":
        sources.extend(["SEC EDGAR: quarterly fundamentals", "Finviz: ownership data"])
    else:
        sources[0] += ", quarterly fundamentals and ownership data"
        if any(row.sec_rules for row in run.results):
            sources.append("SEC EDGAR: quarterly values missing or older on Yahoo")
        if any(row.sec_dilution is not None for row in run.results):
            sources.append("SEC EDGAR: share dilution fallback")
    if finviz_import:
        sources.append("Finviz: ticker import")
    return sources


def write_plus_reports(
    run: PlusRun, formats: list[str], out_dir: Path, now: datetime, *, finviz_import: bool = False
) -> list[Path]:
    run_dir = _new_dir(out_dir, f"{now:%Y-%m-%d_%H%M}-improved")
    headers = (
        "Ticker",
        "Tier",
        "Score",
        "Signal",
        "Timing",
        "Timing score",
        "Verdict",
        "Reference entry USD",
        "Max entry USD",
        "Stop USD",
        "Shares",
        "Risk EUR",
        "Value EUR",
        "Binding constraint",
        "Reasons",
    )
    rows = []
    for row in run.results:
        card, plan = row.scorecard, row.sizing
        reasons = [
            r.code for r in [*row.universe, *row.knockouts] if r.status in ("FAIL", "MISSING_DATA")
        ]
        rows.append(
            [
                row.ticker,
                card.tier if card else None,
                card.score if card else None,
                row.signal.kind if row.signal else None,
                row.timing.phase if row.timing else None,
                row.timing.score if row.timing else None,
                row.verdict,
                plan.entry if plan else None,
                plan.max_entry if plan else None,
                plan.stop if plan else None,
                plan.shares if plan else None,
                plan.risk_eur if plan else None,
                plan.value_eur if plan else None,
                plan.binding_constraint if plan else None,
                row.error or ", ".join([*reasons, *row.entry_reasons]),
            ]
        )
    notes = [
        NOTICE,
        f"iGrowth+ ({run.weights_version}), session {run.as_of}, regime {run.regime}",
        "Sources: " + " | ".join(plus_sources(run, finviz_import=finviz_import)),
    ]
    for fmt in formats:
        path = run_dir / FORMATS[fmt]
        if fmt == "json":
            text = json.dumps(
                {
                    "profile": "improved",
                    "disclaimer": NOTICE,
                    "sources": notes[-1],
                    **dataclasses.asdict(run),
                },
                default=str,
                allow_nan=False,
                indent=2,
            )
        elif fmt == "csv":
            buf = io.StringIO()
            buf.writelines(f"# {note}\n" for note in notes)
            writer = csv.writer(buf, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)
            text = buf.getvalue()
        else:
            lines = [
                *notes,
                "",
                "| " + " | ".join(headers) + " |",
                "| " + " | ".join(["---"] * len(headers)) + " |",
            ]
            lines += ["| " + " | ".join(_md(x) for x in row) + " |" for row in rows]
            text = "\n".join(lines) + "\n"
        path.write_text(text, encoding="utf-8")
    return [run_dir / FORMATS[fmt] for fmt in formats]
