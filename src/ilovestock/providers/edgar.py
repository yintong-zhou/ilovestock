"""Point-in-time US GAAP quarterly facts from public SEC EDGAR filings."""

import json
import logging
import math
import os
import re
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import lxml.html
import requests
from lxml.etree import ParserError

from ilovestock.providers.base import DataError

_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{:010d}.json"
_ARCHIVES = "https://www.sec.gov"
_TICKERS_TTL = 7 * 24 * 60 * 60
_FACTS_TTL = 6 * 60 * 60
_REQUEST_INTERVAL = 0.25  # At most four requests per second per process.
_TIMEOUT = (5, 15)
_REQUEST_LOCK = Lock()
_last_request = 0.0
_FORMS = {"10-Q", "10-Q/A", "10-K", "10-K/A"}
_EARNINGS_FORMS = {"8-K", "8-K/A"}
_SHARE_FORMS = _FORMS | _EARNINGS_FORMS
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
_QUARTER_DAYS = range(70, 111)
_YTD_DAYS = (*range(160, 211), *range(240, 296))
_YEAR_DAYS = range(345, 390)
_MAX_UNANCHORED_QUARTER_AGE = 180
logger = logging.getLogger(__name__)

_FLOWS = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ),
    "gross_profit": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    "depreciation_amortization": (
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
    ),
    "pretax_income": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ),
    "income_tax_expense": ("IncomeTaxExpenseBenefit",),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
}
_QUARTER_ONLY = {
    "eps_diluted": ("EarningsPerShareDiluted", "USD/shares"),
    "shares_diluted_weighted": ("WeightedAverageNumberOfDilutedSharesOutstanding", "shares"),
}
_CASH_TOTAL = ("CashCashEquivalentsAndShortTermInvestments",)
_CASH = ("CashAndCashEquivalentsAtCarryingValue",)
# DebtSecuritiesCurrent is an asset: debt securities held, e.g. NVIDIA's marketable securities.
_SHORT_INVESTMENTS = (
    "ShortTermInvestments",
    "MarketableSecuritiesCurrent",
    "DebtSecuritiesCurrent",
)
_DEBT_TOTAL = (
    "DebtAndCapitalLeaseObligations",
    "DebtAndFinanceLeaseObligations",
    "DebtLongtermAndShorttermCombinedAmount",
)
_LONG_TERM_TOTAL = ("LongTermDebt",)
_CURRENT_DEBT = ("DebtCurrent",)
_LONG_TERM_CURRENT = ("LongTermDebtCurrent", "LongTermDebtAndFinanceLeaseObligationsCurrent")
_LONG_TERM_NONCURRENT = (
    "LongTermDebtNoncurrent",
    "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
)
_SHORT_BORROWINGS = ("ShortTermBorrowings", "CommercialPaper")
_DEPRECIATION = "Depreciation"
_OTHER_DA = "OtherDepreciationAndAmortization"
_INTANGIBLE_AMORTIZATION = "AmortizationOfIntangibleAssets"
_LIABILITY_TAGS = ("Liabilities", "LiabilitiesCurrent", "LiabilitiesNoncurrent")
_BALANCE_TOTAL = "LiabilitiesAndStockholdersEquity"
# Equity with noncontrolling interest first: the residual then also keeps any mezzanine equity.
_EQUITY = (
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "StockholdersEquity",
)


@dataclass(frozen=True)
class Quarter:
    period_end: date
    available_date: date
    values: dict[str, float]
    field_available_dates: dict[str, date] = field(default_factory=dict)
    field_period_ends: dict[str, date] = field(default_factory=dict)


@dataclass(frozen=True)
class DilutedShares:
    period_end: date
    shares: float
    filing_url: str
    year_ago_period_end: date | None = None
    year_ago_shares: float | None = None
    share_precision: float = 0


@dataclass(frozen=True)
class _Fact:
    start: date | None
    end: date
    filed: date
    accession: str
    form: str
    value: float

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1 if self.start else 0


def consecutive_quarters(quarters: list[Quarter]) -> list[Quarter]:
    """Use only the contiguous newest-first run, so a missing quarter cannot shift `q-4`."""
    for i, (newer, older) in enumerate(zip(quarters, quarters[1:], strict=False), 1):
        if (newer.period_end - older.period_end).days not in _QUARTER_DAYS:
            return quarters[:i]
    return quarters


def _read_facts(
    taxonomy: dict, tag: str, unit: str, cutoff: date, *, forms: set[str] = _FORMS
) -> list[_Fact]:
    by_key: dict[tuple[str, date | None, date], _Fact | None] = {}
    for row in taxonomy.get(tag, {}).get("units", {}).get(unit, []):
        try:
            end = date.fromisoformat(row["end"])
            filed = date.fromisoformat(row["filed"])
            start = date.fromisoformat(row["start"]) if "start" in row else None
            form, accession, value = row["form"], row["accn"], row["val"]
            if not (
                form in forms
                and isinstance(accession, str)
                and accession
                and type(value) in (float, int)
                and math.isfinite(value)
                and end <= filed < cutoff  # No time of day in Companyfacts.
                and (start is None or start <= end)
            ):
                continue
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        key = (accession, start, end)
        fact = _Fact(start, end, filed, accession, form, float(value))
        if key in by_key and by_key[key] != fact:
            by_key[key] = None  # conflicting facts in the same context are ambiguous
        else:
            by_key[key] = fact
    return [fact for fact in by_key.values() if fact is not None]


def _vintage(fact: _Fact) -> tuple[date, bool, str]:
    return fact.filed, fact.form.endswith("/A"), fact.accession


def _latest(facts: Iterable[_Fact]) -> _Fact | None:
    return max(facts, default=None, key=_vintage)


def _sum_facts(facts: tuple[_Fact | None, ...]) -> _Fact | None:
    if any(fact is None for fact in facts):
        return None
    known = [fact for fact in facts if fact is not None]
    first = known[0]
    return _Fact(
        first.start,
        first.end,
        max(f.filed for f in known),
        first.accession,
        first.form,
        sum(f.value for f in known),
    )


def _quarter_ends(flows: Iterable[_Fact]) -> list[date]:
    direct, annual, ytd = [], [], []
    for fact in flows:
        if fact.days in _QUARTER_DAYS:
            direct.append(fact)
        elif fact.days in _YEAR_DAYS and fact.form.startswith("10-K"):
            annual.append(fact)
        elif fact.days in _YTD_DAYS:
            ytd.append(fact)
    fiscal_starts = {r.start for r in (*direct, *annual)}
    ends = {r.end for r in (*direct, *annual)}
    ends.update(r.end for r in ytd if r.start in fiscal_starts)
    return sorted(ends, reverse=True)


def _flow(
    sources: Iterable[list[_Fact]], end: date, prev: date | None, *, additive: bool
) -> _Fact | None:
    direct = []
    derived = []
    for series in sources:
        for current in series:
            if current.end != end:
                continue
            if current.days in _QUARTER_DAYS:
                if prev is None or (current.start - prev).days == 1:
                    direct.append(current)
                continue
            if not additive or prev is None:
                continue
            if not (
                current.days in _YTD_DAYS
                or (current.days in _YEAR_DAYS and current.form.startswith("10-K"))
            ):
                continue
            prior = _latest(
                p
                for p in series
                if p.start == current.start and p.end == prev and p.filed <= current.filed
            )
            if prior is not None:
                derived.append(
                    _Fact(
                        current.start,
                        end,
                        current.filed,
                        current.accession,
                        current.form,
                        current.value - prior.value,
                    )
                )
    return _latest(direct) or _latest(derived)


def _accessions(
    tags: dict[str, list[_Fact]], alternatives: Iterable[str], end: date
) -> dict[str, dict[str, _Fact]]:
    by_accession: dict[str, dict[str, _Fact]] = defaultdict(dict)
    for tag in dict.fromkeys(alternatives):
        for fact in tags[tag]:
            if fact.start is None and fact.end == end:
                by_accession[fact.accession][tag] = fact
    return by_accession


def _alternative(facts: dict[str, _Fact], alternatives: tuple[str, ...]) -> _Fact | None:
    return next((facts[tag] for tag in alternatives if tag in facts), None)


def _cash(facts: dict[str, _Fact]) -> _Fact | None:
    return _alternative(facts, _CASH_TOTAL) or _sum_facts(
        (
            _alternative(facts, _CASH),
            _alternative(facts, _SHORT_INVESTMENTS),
        )
    )


def _debt(facts: dict[str, _Fact]) -> _Fact | None:
    current = _alternative(facts, _CURRENT_DEBT) or _sum_facts(
        (
            _alternative(facts, _LONG_TERM_CURRENT),
            _alternative(facts, _SHORT_BORROWINGS),
        )
    )
    return (
        _alternative(facts, _DEBT_TOTAL)
        or _sum_facts((current, _alternative(facts, _LONG_TERM_NONCURRENT)))
        or _sum_facts(
            (_alternative(facts, _LONG_TERM_TOTAL), _alternative(facts, _SHORT_BORROWINGS))
        )
    )


def _combined_da(base: list[_Fact], amortization: list[_Fact]) -> list[_Fact]:
    by_period = {(fact.accession, fact.start, fact.end): fact for fact in amortization}
    return [
        combined
        for fact in base
        if (other := by_period.get((fact.accession, fact.start, fact.end))) is not None
        and (combined := _sum_facts((fact, other))) is not None
    ]


def _liabilities(facts: dict[str, _Fact]) -> _Fact | None:
    """Total liabilities, or the balance-sheet total less equity: never below the liabilities."""
    total, current, noncurrent = (facts.get(tag) for tag in _LIABILITY_TAGS)
    equity = _alternative(facts, _EQUITY)
    residual = None if equity is None else replace(equity, value=-equity.value)
    return (
        total
        or _sum_facts((current, noncurrent))
        or _sum_facts((facts.get(_BALANCE_TOTAL), residual))
    )


_POINTS = {
    "total_equity": (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ),
    "noncontrolling_interest": ("MinorityInterest",),
    "preferred_equity": ("PreferredStockValue", "PreferredStockCarryingValue"),
}


def parse_companyfacts(raw: dict, cutoff: date) -> list[Quarter]:
    """Normalize consolidated filed US GAAP values available before the session's date.

    Direct quarterly values support every field. For additive flows only, a quarter
    may be the difference of adjacent same-origin YTD facts in the same concept/unit.
    The provider leaves split reconciliation to the caller, which has market data.
    """
    company = raw.get("facts", {})
    gaap = company.get("us-gaap", {})
    cash_tags = (*_CASH_TOTAL, *_CASH, *_SHORT_INVESTMENTS)
    debt_tags = (
        *_DEBT_TOTAL,
        *_LONG_TERM_TOTAL,
        *_CURRENT_DEBT,
        *_LONG_TERM_CURRENT,
        *_LONG_TERM_NONCURRENT,
        *_SHORT_BORROWINGS,
    )
    point_tags = (*cash_tags, *debt_tags, *_LIABILITY_TAGS, _BALANCE_TOTAL)
    point_tags += tuple(tag for names in _POINTS.values() for tag in names)
    flows = {
        tag: _read_facts(gaap, tag, "USD", cutoff) for aliases in _FLOWS.values() for tag in aliases
    }
    depreciation, other_da, amortization = (
        _read_facts(gaap, tag, "USD", cutoff)
        for tag in (_DEPRECIATION, _OTHER_DA, _INTANGIBLE_AMORTIZATION)
    )
    split_da = [_combined_da(series, amortization) for series in (depreciation, other_da)]
    points = {tag: _read_facts(gaap, tag, "USD", cutoff) for tag in point_tags}
    quarter_only = {
        key: _read_facts(gaap, tag, unit, cutoff) for key, (tag, unit) in _QUARTER_ONLY.items()
    }
    share_count = _read_facts(gaap, "CommonStockSharesOutstanding", "shares", cutoff)
    cover_shares = _read_facts(
        company.get("dei", {}), "EntityCommonStockSharesOutstanding", "shares", cutoff
    )
    period_facts = [
        r
        for key in ("revenue", "operating_income", "cfo", "net_income")
        for tag in _FLOWS[key]
        for r in flows[tag]
    ]
    ends = _quarter_ends(period_facts)
    periods = []
    for i, end in enumerate(ends):
        previous = ends[i + 1] if i + 1 < len(ends) else None
        if previous is not None and (end - previous).days not in _QUARTER_DAYS:
            previous = None
        observed = {
            key: _flow((flows[tag] for tag in tags), end, previous, additive=True)
            for key, tags in _FLOWS.items()
        }
        if observed["depreciation_amortization"] is None:
            observed["depreciation_amortization"] = _flow(split_da, end, previous, additive=True)
        observed["depreciation_amortization_lower_bound"] = _flow(
            (depreciation, other_da, amortization), end, previous, additive=True
        )
        observed.update(
            {
                key: _flow((series,), end, previous, additive=False)
                for key, series in quarter_only.items()
            }
        )
        observed.update(
            {
                key: _latest(
                    r for tag in tags for r in points[tag] if r.end == end and r.start is None
                )
                for key, tags in _POINTS.items()
            }
        )
        for key, tags, combine in (
            ("cash_and_short_term_investments", cash_tags, _cash),
            ("total_debt", debt_tags, _debt),
            ("debt_upper_bound", (*_LIABILITY_TAGS, _BALANCE_TOTAL, *_EQUITY), _liabilities),
        ):
            combinations = (combine(r) for r in _accessions(points, tags, end).values())
            observed[key] = _latest(r for r in combinations if r is not None)
        observed["cash_lower_bound"] = _latest(
            r for r in points[_CASH[0]] if r.end == end and r.start is None
        )
        period_accessions = {
            r.accession for r in period_facts if r.end == end and (r.filed - end).days <= 120
        }
        observed["shares_outstanding"] = _latest(
            r for r in share_count if r.end == end and r.start is None
        ) or _latest(
            r
            for r in cover_shares
            if r.accession in period_accessions and end <= r.end and r.start is None
        )
        known = {key: r for key, r in observed.items() if r is not None}
        if known:
            periods.append(
                Quarter(
                    period_end=end,
                    available_date=max(r.filed for r in known.values()),
                    values={
                        key: abs(r.value) if key == "capex" else r.value for key, r in known.items()
                    },
                    field_available_dates={key: r.filed for key, r in known.items()},
                    field_period_ends={key: r.end for key, r in known.items()},
                )
            )
    return periods


def _diluted_share_comparison(
    raw: dict, cik: int, cutoff: date, period_end: date | None
) -> DilutedShares | None:
    tag, unit = _QUARTER_ONLY["shares_diluted_weighted"]
    gaap = raw["facts"].get("us-gaap", {})
    facts = [
        fact
        for fact in _read_facts(gaap, tag, unit, cutoff, forms=_SHARE_FORMS)
        if fact.days in _QUARTER_DAYS and fact.value > 0 and _ACCESSION.fullmatch(fact.accession)
    ]
    if not facts:
        return None
    if period_end is None:
        # If Yahoo has no statement, do not fall back to shares from an older
        # quarter when EDGAR has already reported results for a newer one.
        newest_shares = max(fact.end for fact in facts)
        quarters = parse_companyfacts(raw, cutoff)
        period_end = max(newest_shares, quarters[0].period_end) if quarters else newest_shares
        if (cutoff - period_end).days > _MAX_UNANCHORED_QUARTER_AGE:
            return None
        tolerance = 0
    else:
        tolerance = 7  # Yahoo uses nominal month ends for some 52/53-week fiscal calendars.
    matching = [fact for fact in facts if abs((fact.end - period_end).days) <= tolerance]
    if not matching:
        return None
    current = max(matching, key=lambda fact: (-abs((fact.end - period_end).days), _vintage(fact)))
    if sum(fact.accession == current.accession for fact in matching) != 1:
        return None
    # A comparative from the same filing shares the reporting basis, including
    # any retrospective split adjustment. Never combine independent filings.
    prior = [
        fact
        for fact in facts
        if fact.accession == current.accession
        and fact.form == current.form
        and fact.filed == current.filed
        and 350 <= (current.end - fact.end).days <= 380
        and 350 <= (current.start - fact.start).days <= 380
    ]
    url = f"{_ARCHIVES}{_filing_directory(cik, current.accession)}{current.accession}-index.htm"
    return DilutedShares(
        current.end,
        current.value,
        url,
        prior[0].end if len(prior) == 1 else None,
        prior[0].value if len(prior) == 1 else None,
    )


def _filing_directory(cik: int, accession: str) -> str:
    return f"/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"


def _request(url: str, user_agent: str) -> requests.Response | None:
    global _last_request
    try:
        with _REQUEST_LOCK:
            wait = _REQUEST_INTERVAL - (time.monotonic() - _last_request)
            if wait > 0:
                time.sleep(wait)
            _last_request = time.monotonic()
            response = requests.get(url, headers={"User-Agent": user_agent}, timeout=_TIMEOUT)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response
    except requests.RequestException as exc:
        raise DataError(f"SEC EDGAR request failed: {exc}") from exc


def _download(url: str, user_agent: str) -> dict | None:
    response = _request(url, user_agent)
    if response is None:
        return None
    try:
        return response.json()
    except ValueError as exc:
        raise DataError(f"Invalid SEC EDGAR JSON from {url}") from exc


def _download_html(url: str, user_agent: str) -> dict | None:
    response = _request(url, user_agent)
    return (
        None if response is None else {"html": response.content.decode("utf-8", errors="replace")}
    )


def _validated_html(raw: dict) -> dict:
    if not isinstance(raw["html"], str):
        raise ValueError("invalid SEC EDGAR HTML")
    return raw


def _exhibit_path(html: str, directory: str) -> str | None:
    try:
        page = lxml.html.fromstring(html)
    except (ParserError, ValueError):
        return None
    links = set(page.xpath('//tr[td[4][normalize-space(.)="EX-99.1"]]/td[3]/a/@href'))
    if len(links) != 1:
        return None
    link = links.pop()
    if link.startswith(directory) and re.fullmatch(
        r"[A-Za-z0-9_.-]+\.html?", link[len(directory) :]
    ):
        return link
    return None


def _validated_filings(raw: dict) -> dict:
    recent = raw["filings"]["recent"]
    fields = [recent[column] for column in ("form", "items", "filingDate", "accessionNumber")]
    if not all(isinstance(field, list) and len(field) == len(fields[0]) for field in fields):
        raise ValueError("invalid SEC EDGAR submissions")
    return recent


def _normalize_ticker(ticker: str) -> str:
    return ticker.upper().replace(".", "-")


def _ticker_map(raw: dict) -> dict[str, int]:
    ticker_col, cik_col = (raw["fields"].index(name) for name in ("ticker", "cik"))
    mappings: dict[str, set[int]] = defaultdict(set)
    for row in raw["data"]:
        ticker, cik = row[ticker_col], row[cik_col]
        if isinstance(ticker, str) and type(cik) is int and 0 < cik <= 9_999_999_999:
            mappings[_normalize_ticker(ticker)].add(cik)
    if not mappings:
        raise ValueError("empty EDGAR ticker map")
    return {ticker: next(iter(ciks)) for ticker, ciks in mappings.items() if len(ciks) == 1}


def _validated_facts(raw: dict) -> dict:
    if not isinstance(raw["facts"], dict):
        raise ValueError("invalid EDGAR facts")
    return raw


class EdgarProvider:
    def __init__(self, user_agent: str, cache_dir: Path):
        if not re.fullmatch(r"[^\r\n]+ [^\s@]+@[^\s@]+\.[^\s@]+", user_agent.strip()):
            raise ValueError("SEC EDGAR User-Agent requires an app name and contact email")
        self.user_agent = user_agent.strip()
        self.cache_dir = cache_dir
        self._tickers: dict[str, int] | None = None
        self._tickers_until = 0.0
        self._tickers_lock = Lock()

    def _cached(
        self,
        name: str,
        url: str,
        ttl: int,
        parse: Callable[[dict], dict],
        *,
        download: Callable[[str, str], dict | None] | None = None,
    ) -> dict | None:
        path = self.cache_dir / name
        try:
            if time.time() - path.stat().st_mtime < ttl:
                return parse(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError):
            pass
        raw = (download or _download)(url, self.user_agent)
        if raw is None:
            return None
        try:
            data = parse(raw)
        except (KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
            raise DataError("SEC EDGAR response schema changed") from exc

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(
                dir=self.cache_dir, delete=False, mode="w", encoding="utf-8"
            ) as tmp:
                temporary = Path(tmp.name)
                json.dump(raw, tmp, separators=(",", ":"))
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return data

    def _issuer(self, ticker: str, *, single_listing: bool = False) -> int | None:
        with self._tickers_lock:
            if self._tickers is None or time.monotonic() >= self._tickers_until:
                self._tickers = self._cached(
                    "tickers.json", _TICKERS_URL, _TICKERS_TTL, _ticker_map
                )
                if self._tickers is None:
                    raise DataError("SEC EDGAR ticker map unavailable")
                self._tickers_until = time.monotonic() + _TICKERS_TTL
            cik = self._tickers.get(_normalize_ticker(ticker))
            # Companyfacts is entity-wide. With several listed symbols it
            # cannot establish which class the diluted denominator represents.
            if single_listing and sum(mapped == cik for mapped in self._tickers.values()) != 1:
                return None
        return cik

    def _companyfacts(self, cik: int) -> dict | None:
        return self._cached(f"{cik}.json", _FACTS_URL.format(cik), _FACTS_TTL, _validated_facts)

    def quarters(self, ticker: str, cutoff: date) -> list[Quarter]:
        cik = self._issuer(ticker)
        if cik is None:
            return []
        raw = self._companyfacts(cik)
        return [] if raw is None else parse_companyfacts(raw, cutoff)

    def diluted_shares(
        self, ticker: str, cutoff: date, period_end: date | None
    ) -> DilutedShares | None:
        cik = self._issuer(ticker, single_listing=True)
        if cik is None:
            return None
        raw = self._companyfacts(cik)
        try:
            evidence = (
                None if raw is None else _diluted_share_comparison(raw, cik, cutoff, period_end)
            )
            expected_end = evidence.period_end if evidence is not None else period_end
            if expected_end is None and raw is not None:
                quarters = parse_companyfacts(raw, cutoff)
                if (
                    quarters
                    and (cutoff - quarters[0].period_end).days <= _MAX_UNANCHORED_QUARTER_AGE
                ):
                    expected_end = quarters[0].period_end
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
            raise DataError("Invalid SEC EDGAR diluted share facts") from exc
        if evidence is not None and evidence.year_ago_shares is not None:
            return evidence
        if expected_end is None:
            return evidence
        try:
            release = self._release_diluted_shares(cik, cutoff, expected_end)
        except (DataError, OSError):
            logger.warning(
                "SEC EDGAR earnings exhibit unavailable", exc_info=True, extra={"ticker": ticker}
            )
            return evidence
        if evidence is None:
            return release
        if (
            release is not None
            and release.year_ago_shares is not None
            and evidence.period_end == release.period_end
            and abs(evidence.shares - release.shares) <= release.share_precision / 2
        ):
            return release
        return evidence

    def _release_diluted_shares(
        self, cik: int, cutoff: date, period_end: date
    ) -> DilutedShares | None:
        from ilovestock.providers.edgar_exhibits import diluted_shares_from_exhibit

        recent = self._cached(
            f"{cik}-submissions.json", _SUBMISSIONS_URL.format(cik), _FACTS_TTL, _validated_filings
        )
        if recent is None:
            return None
        filings = []
        for form, items, filed, accession in zip(
            recent["form"],
            recent["items"],
            recent["filingDate"],
            recent["accessionNumber"],
            strict=True,
        ):
            try:
                day = date.fromisoformat(filed)
                if (
                    form in _EARNINGS_FORMS
                    and "2.02" in (item.strip() for item in items.split(","))
                    and day < cutoff
                    and 0 <= (day - period_end).days <= 120
                    and _ACCESSION.fullmatch(accession)
                ):
                    filings.append((day, accession))
            except (TypeError, ValueError, AttributeError):
                continue
        for filing_day, accession in sorted(filings, reverse=True)[:3]:
            directory = _filing_directory(cik, accession)
            index = self._cached(
                f"{cik}-{accession}-index.json",
                f"{_ARCHIVES}{directory}{accession}-index.htm",
                _TICKERS_TTL,
                _validated_html,
                download=_download_html,
            )
            path = _exhibit_path(index["html"], directory) if index is not None else None
            if path is None:
                continue
            url = f"{_ARCHIVES}{path}"
            exhibit = self._cached(
                f"{cik}-{accession}-exhibit.json",
                url,
                _TICKERS_TTL,
                _validated_html,
                download=_download_html,
            )
            if (
                exhibit is not None
                and (evidence := diluted_shares_from_exhibit(exhibit["html"], period_end, url))
                and evidence.period_end <= filing_day
            ):
                return evidence
        return None
