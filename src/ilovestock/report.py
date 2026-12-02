"""Terminal output (Rich): summary table, optional per-ticker detail, disclaimer."""

from rich.console import Console, Group
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from ilovestock.models import (
    DISCLAIMER,
    CriterionResult,
    Quality,
    Status,
    TickerAnalysis,
    TradePlan,
    Verdict,
)
from ilovestock.plus import PlusRun
from ilovestock.screener import ScreenResult

STATUS_STYLE = {Status.PASS: "green", Status.FAIL: "red", Status.ND: "yellow"}
QUALITY_NOTE = "informative, does not change the verdict"


def _fmt(v: float | None) -> str:
    return "N/D" if v is None else f"{v:,.2f}"


def print_plus(run: PlusRun, console: Console, *, detail: bool = False, scan: bool = False) -> None:
    breadth = f"{run.breadth:.1%}" if run.breadth is not None else "N/D"
    console.print(
        f"iGrowth+ · {run.as_of} · {run.regime} · breadth {breadth} · "
        f"{run.liquid_count}/{run.universe_size} liquid · weights {run.weights_version}"
    )
    if run.coverage_errors:
        console.print(f"Coverage gaps: {escape(', '.join(run.coverage_errors))}")
    table = Table()
    for label in ("Ticker", "Tier", "Score", "Signal", "Shares", "Entry status"):
        table.add_column(label)
    selected = set(run.shortlist) if scan and not detail else None
    for row in run.results:
        if selected is not None and row.ticker not in selected:
            continue
        card = row.scorecard
        exclusions = [
            r.code for r in [*row.universe, *row.knockouts] if r.status in ("FAIL", "MISSING_DATA")
        ]
        reasons = [*exclusions, *row.entry_reasons]
        table.add_row(
            row.ticker,
            card.tier if card else "—",
            _fmt(card.score) if card else "—",
            row.signal.kind if row.signal else "—",
            str(row.sizing.shares) if row.sizing else "—",
            "CANDIDATE" if row.candidate else escape(row.error or ", ".join(reasons)),
        )
    console.print(table)
    if scan and not run.shortlist:
        console.print("No PRIMARY or SECONDARY stocks in the sample.")
    if detail:
        for row in run.results:
            if not row.scorecard:
                continue
            console.print(
                f"[bold]{row.ticker}[/] · missing {row.scorecard.missing_points} points · "
                + ", ".join(f"{key} {value}" for key, value in row.scorecard.blocks.items())
            )
            for rule in row.scorecard.criteria:
                console.print(
                    escape(
                        f"  {rule.id} {rule.status} {rule.points}/{rule.max} "
                        f"{rule.values} {rule.reason}".strip()
                    )
                )
            if plan := row.sizing:
                console.print(
                    f"  Next open ≤ {_fmt(plan.max_entry)} USD · stop {_fmt(plan.stop)} USD · "
                    f"risk {_fmt(plan.risk_eur)} EUR · cap {plan.binding_constraint or 'N/D'}"
                )
    console.print("Sizing is indicative. Portfolio constraints require actual holdings and cash.")
    console.print(f"[bold yellow]{DISCLAIMER}[/]")


def _roic(q: Quality) -> str:
    return "N/D" if q.roic_pct is None else f"{q.roic_pct:.1f}%"


def _margin_change(q: Quality) -> str:
    return "N/D" if q.margin_change_pt is None else f"{q.margin_change_pt:+.1f} pt"


def quality_text(q: Quality) -> str:
    return f"ROIC {_roic(q)}, op. margin {_margin_change(q)}"


def _rank(r: int | None) -> str:
    return "N/D" if r is None else f"#{r}"


def screen_table(result: ScreenResult) -> Table:
    # ASCII headers: a Windows pipe (cp1252) mangles symbols like the delta sign
    t = Table(title="ilovestock: screen")
    for col in ("#", "Ticker", "Market cap", "ROIC", "Op. margin chg (1y)", "Score", "Ranks"):
        t.add_column(col, justify="right" if col in ("#", "ROIC", "Score") else "left")
    for i, h in enumerate(result.hits, 1):
        t.add_row(
            str(i),
            h.ticker,
            h.market_cap or "N/D",
            _roic(h.quality),
            _margin_change(h.quality),
            str(int(h.score + 0.5)),  # half up, like Math.round in the web app
            f"ROIC {_rank(h.roic_rank)}, margin {_rank(h.margin_rank)} of {result.passed}",
        )
    return t


VERDICT_STYLE = {
    Verdict.BUY: "bold green",
    Verdict.BUY_INCOMPLETE: "bold yellow",
    Verdict.NO_BUY: "red",
}


def summary(results: list[TickerAnalysis]) -> Table:
    t = Table(title="ilovestock: verdicts")
    dated = any(r.plan and r.plan.setup_date for r in results)
    entry = ("Ref. entry", "Setup session") if dated else ("Entry",)
    for col in ("Ticker", "Verdict", *entry, "Stop", "Target", "Shares", "FAIL / N/D criteria"):
        t.add_column(col)
    for r in results:
        p = r.plan
        style = VERDICT_STYLE[r.verdict]
        t.add_row(
            r.ticker,
            f"[{style}]{r.verdict}[/]",
            _fmt(p.entry if p else None),
            *([str(p.setup_date) if p and p.setup_date else "N/D"] if dated else []),
            _fmt(p.stop if p else None),
            _fmt(p.target if p else None),
            str(p.shares) if p else "N/D",
            escape("\n".join(r.reasons)),
        )
    return t


def _criteria_table(title: str, items: list[CriterionResult]) -> Table:
    t = Table(title=title, title_justify="left")
    for col in ("Criterion", "Value", "Threshold", "Status", "Note"):
        t.add_column(col)
    for c in items:
        value = "N/D" if c.value is None else str(c.value)
        status = f"[{STATUS_STYLE[c.status]}]{c.status}[/]"
        t.add_row(c.name, escape(value), c.threshold, status, escape(c.note))
    return t


def plan_lines(p: TradePlan) -> list[str]:
    """Trade plan as plain text lines (shared by terminal and file reports)."""
    entry = "Reference entry" if p.setup_date else "Entry"
    lines = [
        f"{entry} {p.entry:.2f}  Stop {p.stop:.2f}  Target {_fmt(p.target)}",
        f"Shares {p.shares} (constraint: {p.binding or 'N/D'}), value {p.position_value:,.2f}",
        f"Max loss {p.max_loss:,.2f}, effective risk {p.effective_risk:,.2f}"
        f" (profile {p.risk_band})",
        f"Initial trailing stop: {_fmt(p.trailing_stop_10w)} (10w), "
        f"{_fmt(p.trailing_stop_8w)} (8w, faster exit)",
        *p.info,
    ]
    if p.setup_date:
        lines.insert(0, f"Setup session {p.setup_date}")
    if p.discarded:
        lines.append(f"Discarded: {p.discarded}")
    return lines


def detail(r: TickerAnalysis) -> Panel:
    if r.error:
        return Panel(escape(r.error), title=r.ticker, border_style="red")
    fundamental = _criteria_table("Fundamental", [*r.fundamental, r.earnings])
    if r.quality:  # a shown row only: kept out of the criteria, so the verdict never sees it
        fundamental.add_row("Quality", quality_text(r.quality), "-", "[cyan]INFO[/]", QUALITY_NOTE)
    parts: list = [fundamental, _criteria_table("Technical", r.technical)]
    if r.plan:
        lines = [escape(line) for line in plan_lines(r.plan)]
        if r.plan.discarded:
            lines[-1] = f"[red]{lines[-1]}[/]"
        parts.append(Panel("\n".join(lines), title="Trade plan"))
    style = VERDICT_STYLE[r.verdict]
    return Panel(
        Group(*parts),
        title=f"{r.ticker}: {r.verdict}  (prices as of {r.data_date}, "
        f"fundamentals as of {r.fundamentals_date or 'N/D'})",
        border_style=style,
    )


def print_report(results: list[TickerAnalysis], show_detail: bool, console: Console) -> None:
    console.print(summary(results))
    if show_detail:
        for r in results:
            console.print(detail(r))
    console.print(f"[bold yellow]{DISCLAIMER}[/] Recheck entry and stop on the live price.")
