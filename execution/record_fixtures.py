"""Record live Yahoo/Finviz responses as offline test fixtures.

Hits the network: run only on purpose, then commit the files in tests/fixtures/.
Usage: python execution/record_fixtures.py [TICKER] [FINVIZ_SCREENER_URL]
       python execution/record_fixtures.py --screen   # first page of `ilovestock screen`'s URL
       python execution/record_fixtures.py --plus-sample   # iGrowth+ sample URL, prefilter on
"""

import json
import sys
from pathlib import Path

import finviz
import requests
import yfinance as yf

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def record_yahoo(ticker: str) -> None:
    t = yf.Ticker(ticker)
    t.history(period="2y", auto_adjust=True).to_csv(OUT / f"{ticker}_history.csv")
    if ticker.startswith("^"):
        return
    t.quarterly_income_stmt.to_csv(OUT / f"{ticker}_income.csv")
    info = {k: t.info.get(k) for k in ("returnOnEquity", "marketCap", "heldPercentInstitutions")}
    (OUT / f"{ticker}_info.json").write_text(json.dumps(info, indent=2))
    cal = {k: [str(d) for d in v] for k, v in t.calendar.items() if k == "Earnings Date"}
    (OUT / f"{ticker}_calendar.json").write_text(json.dumps(cal, indent=2))


def record_finviz(ticker: str, screener_url: str) -> None:
    stock = finviz.get_stock(ticker)
    (OUT / f"{ticker}_finviz.json").write_text(json.dumps(stock, indent=2))
    for i, r in enumerate((1, 21), start=1):
        resp = requests.get(screener_url, params={"r": r}, headers={"User-Agent": UA}, timeout=30)
        resp.raise_for_status()
        (OUT / f"finviz_screener_p{i}.html").write_text(resp.text, encoding="utf-8")


def record_screen() -> None:
    """Default-config screener page: its applied-filter list proves Finviz knows each code."""
    from ilovestock.config import load
    from ilovestock.screener import screener_url

    url = screener_url(load(Path("does-not-exist.toml")))
    resp = requests.get(url, params={"r": 1}, headers={"User-Agent": UA}, timeout=30)
    resp.raise_for_status()
    (OUT / "finviz_screener_default.html").write_text(resp.text, encoding="utf-8")
    print(url)


def record_plus_sample() -> None:
    """iGrowth+ sample page with the fundamental prefilter: Finviz must list it as applied."""
    from ilovestock.providers.plus import _SCREENER, sample_filters
    from ilovestock.strategy_config import load_strategies

    rules = load_strategies(Path("does-not-exist.toml")).improved
    rules["universe"]["sample_prefilter"] = True
    url = _SCREENER.format("small", sample_filters(rules))
    resp = requests.get(url, params={"r": 1}, headers={"User-Agent": UA}, timeout=30)
    resp.raise_for_status()
    (OUT / "finviz_screener_plus_prefilter.html").write_text(resp.text, encoding="utf-8")
    print(url)


if __name__ == "__main__":
    if sys.argv[1:] == ["--plus-sample"]:
        record_plus_sample()
        sys.exit()
    if sys.argv[1:] == ["--screen"]:
        record_screen()
        sys.exit()
    ticker = sys.argv[1] if len(sys.argv) > 1 else "HZO"
    url = (
        sys.argv[2]
        if len(sys.argv) > 2
        else "https://finviz.com/screener.ashx?v=111&f=cap_small,fa_salesqoq_o20,geo_usa"
    )
    OUT.mkdir(parents=True, exist_ok=True)
    record_yahoo(ticker)
    record_yahoo("^GSPC")
    record_finviz(ticker, url)
    print(f"Fixtures written to {OUT}")
