from datetime import date

import pytest
import requests

from ilovestock.providers.base import DataError


def filing(end, filed, val, *, start=None, form="10-Q", accn=None):
    row = {"end": end, "filed": filed, "val": val, "form": form, "accn": accn or filed}
    if start is not None:
        row["start"] = start
    return row


def payload(**tags):
    facts = {}
    for tag, observations in tags.items():
        if tag == "EarningsPerShareDiluted":
            unit = "USD/shares"
        elif tag in {
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            "CommonStockSharesOutstanding",
        }:
            unit = "shares"
        else:
            unit = "USD"
        facts[tag] = {"units": {unit: observations}}
    return {"cik": 1234, "facts": {"us-gaap": facts}}


def test_filings_and_later_restatements_are_cut_off_by_availability():
    from ilovestock.providers.edgar import parse_companyfacts

    early = filing("2024-03-31", "2024-05-08", 100, start="2024-01-01")
    late = filing("2024-03-31", "2024-08-08", 115, start="2024-01-01", form="10-Q/A")
    next_q = filing("2024-06-30", "2024-08-08", 120, start="2024-04-01")
    facts = payload(Revenues=[late, next_q, early])

    assert parse_companyfacts(facts, date(2024, 5, 1)) == []
    assert parse_companyfacts(facts, date(2024, 5, 8)) == []  # filing time unavailable
    before = parse_companyfacts(facts, date(2024, 8, 8))
    assert [(q.period_end, q.available_date, q.values["revenue"]) for q in before] == [
        (date(2024, 3, 31), date(2024, 5, 8), 100)
    ]
    after = parse_companyfacts(facts, date(2024, 8, 9))
    assert [q.values["revenue"] for q in after] == [120, 115]


def test_ytd_flows_divide_into_adjacent_quarters_without_differencing_eps():
    from ilovestock.providers.edgar import parse_companyfacts

    def ytd(q_end, filed, value, form="10-Q"):
        return filing(q_end, filed, value, start="2024-01-01", form=form)

    sales = [
        ytd("2024-03-31", "2024-05-01", 100),
        ytd("2024-06-30", "2024-08-01", 230),
        ytd("2024-09-30", "2024-11-01", 360),
        ytd("2024-12-31", "2025-02-01", 530, "10-K"),
    ]
    facts = payload(
        Revenues=sales,
        NetCashProvidedByUsedInOperatingActivities=[
            ytd("2024-09-30", "2024-11-01", 70),
            ytd("2024-12-31", "2025-02-01", 93, "10-K"),
            filing("2024-09-30", "2025-04-01", 78, start="2024-01-01", form="10-Q/A"),
        ],
        EarningsPerShareDiluted=[
            ytd("2024-09-30", "2024-11-01", 3),
            ytd("2024-12-31", "2025-02-01", 5, "10-K"),
        ],
        WeightedAverageNumberOfDilutedSharesOutstanding=[
            ytd("2024-09-30", "2024-11-01", 100),
            ytd("2024-12-31", "2025-02-01", 101, "10-K"),
        ],
    )

    quarters = parse_companyfacts(facts, date(2025, 5, 1))
    assert [q.values["revenue"] for q in quarters] == [170, 130, 130, 100]
    assert quarters[0].values["cfo"] == 23
    assert quarters[0].available_date == date(2025, 2, 1)
    assert "eps_diluted" not in quarters[0].values
    assert "shares_diluted_weighted" not in quarters[0].values


def test_cash_and_debt_require_complete_compatible_components():
    from ilovestock.providers.edgar import parse_companyfacts

    def point(value, accession="new"):
        return filing("2024-09-30", "2024-11-01", value, accn=accession)

    facts = payload(
        OperatingIncomeLoss=[
            filing("2024-09-30", "2024-11-01", 50, start="2024-07-01", accn="new")
        ],
        CashAndCashEquivalentsAtCarryingValue=[point(15), point(10, "old")],
        MarketableSecuritiesCurrent=[point(5)],
        LongTermDebtNoncurrent=[point(20)],
        LongTermDebtCurrent=[point(6)],
        CommercialPaper=[point(5, "old")],
    )

    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert q.values["cash_and_short_term_investments"] == 20
    assert "total_debt" not in q.values
    facts["facts"]["us-gaap"]["CommercialPaper"]["units"]["USD"].append(point(7))
    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert q.values["total_debt"] == 33


def test_mismatched_cumulative_periods_and_fiscal_gaps_stay_missing():
    from ilovestock.providers.edgar import consecutive_quarters, parse_companyfacts

    facts = payload(
        Revenues=[
            filing("2024-03-31", "2024-05-01", 90, start="2024-01-01"),
            filing("2024-09-30", "2024-11-01", 150, start="2024-07-01"),
        ],
        NetCashProvidedByUsedInOperatingActivities=[
            filing("2024-06-30", "2024-08-01", 25, start="2024-01-03"),
            filing("2024-09-30", "2024-11-01", 40, start="2024-01-01"),
        ],
    )

    quarters = parse_companyfacts(facts, date(2024, 11, 2))
    assert "cfo" not in quarters[0].values
    assert [q.period_end for q in consecutive_quarters(quarters)] == [date(2024, 9, 30)]


def test_cover_share_count_preserves_effective_date_for_split_adjustment():
    from ilovestock.providers.edgar import parse_companyfacts

    facts = payload(Revenues=[filing("2024-03-31", "2024-05-08", 100, start="2024-01-01")])
    facts["facts"]["dei"] = {
        "EntityCommonStockSharesOutstanding": {
            "units": {"shares": [filing("2024-04-28", "2024-05-08", 500)]}
        }
    }

    [q] = parse_companyfacts(facts, date(2024, 5, 9))
    assert q.values["shares_outstanding"] == 500
    assert q.field_period_ends["shares_outstanding"] == date(2024, 4, 28)


def test_provider_disk_cache_preserves_cutoff_and_distinguishes_missing_issuer(
    tmp_path, monkeypatch
):
    from ilovestock.providers.edgar import EdgarProvider

    class Response:
        status_code = 200

        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

        def raise_for_status(self):
            pass

    def get(url, headers, timeout):
        assert headers["User-Agent"] == "iLoveStock dev@example.com"
        assert all(seconds > 0 for seconds in timeout)
        if url.endswith("company_tickers_exchange.json"):
            return Response(
                {
                    "fields": ["cik", "name", "ticker", "exchange"],
                    "data": [[1234, "Test Corp", "XYZ-A", "NYSE"]],
                }
            )
        assert url.endswith("companyfacts/CIK0000001234.json")
        return Response(
            payload(Revenues=[filing("2024-03-31", "2024-05-08", 100, start="2024-01-01")])
        )

    monkeypatch.setattr("requests.get", get)
    provider = EdgarProvider("iLoveStock dev@example.com", tmp_path)
    assert provider.quarters("XYZ.A", date(2024, 5, 9))[0].values["revenue"] == 100

    def unavailable(*args, **kwargs):
        raise requests.Timeout("unavailable")

    monkeypatch.setattr("requests.get", unavailable)
    cached = EdgarProvider("iLoveStock dev@example.com", tmp_path)
    assert cached.quarters("XYZ.A", date(2024, 5, 1)) == []
    assert cached.quarters("UNKNOWN", date(2024, 5, 9)) == []
    with pytest.raises(DataError, match="EDGAR"):
        EdgarProvider("iLoveStock dev@example.com", tmp_path / "empty").quarters(
            "XYZ.A", date(2024, 5, 9)
        )


def test_provider_requires_declared_contact(tmp_path):
    from ilovestock.providers.edgar import EdgarProvider

    with pytest.raises(ValueError, match="User-Agent"):
        EdgarProvider("just an app name", tmp_path)


@pytest.mark.parametrize(
    ("prior_accession", "prior_filed", "expected_prior"),
    [
        ("0000001234-26-000010", "2026-11-02", 1_323_808_000),
        ("0000001234-25-000010", "2025-11-02", None),
        ("0000001234-26-000010", "2026-12-02", None),
    ],
)
def test_diluted_shares_pair_only_matching_quarters_from_one_available_filing(
    prior_accession, prior_filed, expected_prior
):
    from ilovestock.providers.edgar import _diluted_share_comparison

    accession = "0000001234-26-000010"
    facts = payload(
        WeightedAverageNumberOfDilutedSharesOutstanding=[
            filing(
                "2026-09-26",
                "2026-11-02",
                1_311_064_000,
                start="2026-06-28",
                accn=accession,
                form="8-K",
            ),
            filing(
                "2025-09-27",
                prior_filed,
                1_323_808_000,
                start="2025-06-29",
                accn=prior_accession,
                form="8-K",
            ),
            filing(
                "2025-09-27",
                "2026-11-02",
                1_400_000_000,
                start="2024-09-29",
                accn=accession,
                form="10-K",
            ),
        ]
    )
    evidence = _diluted_share_comparison(facts, 1234, date(2026, 12, 2), date(2026, 9, 30))
    assert (evidence.period_end, evidence.shares) == (date(2026, 9, 26), 1_311_064_000)
    assert evidence.year_ago_shares == expected_prior
    assert evidence.filing_url.startswith("https://www.sec.gov/Archives/edgar/data/1234/")
    assert _diluted_share_comparison(facts, 1234, date(2026, 12, 2), date(2026, 6, 30)) is None


def test_diluted_shares_never_reuse_an_old_quarter_when_latest_is_unavailable():
    from ilovestock.providers.edgar import _diluted_share_comparison

    facts = payload(
        Revenues=[filing("2026-09-30", "2026-11-02", 100, start="2026-07-01")],
        WeightedAverageNumberOfDilutedSharesOutstanding=[
            filing(
                "2026-06-30",
                "2026-08-03",
                100,
                start="2026-04-01",
                accn="0000001234-26-000009",
            ),
        ],
    )
    assert _diluted_share_comparison(facts, 1234, date(2026, 12, 2), None) is None


def test_diluted_share_fallback_uses_cached_companyfacts_for_single_listings(tmp_path, monkeypatch):
    import json

    from ilovestock.providers.edgar import EdgarProvider

    (tmp_path / "tickers.json").write_text(
        json.dumps(
            {
                "fields": ["ticker", "cik"],
                "data": [["SINGLE", 1234], ["DUAL-A", 2345], ["DUAL-B", 2345]],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "1234.json").write_text(
        json.dumps(
            payload(
                WeightedAverageNumberOfDilutedSharesOutstanding=[
                    filing(
                        "2026-09-30",
                        "2026-11-02",
                        110,
                        start="2026-07-01",
                        accn="0000001234-26-000010",
                    ),
                    filing(
                        "2025-09-30",
                        "2026-11-02",
                        100,
                        start="2025-07-01",
                        accn="0000001234-26-000010",
                    ),
                ]
            )
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "ilovestock.providers.edgar._download", lambda *_: pytest.fail("unexpected SEC request")
    )
    provider = EdgarProvider("iLoveStock dev@example.com", tmp_path)
    evidence = provider.diluted_shares("SINGLE", date(2026, 12, 2), date(2026, 9, 30))
    assert (evidence.shares, evidence.year_ago_shares) == (110, 100)
    assert provider.diluted_shares("DUAL.B", date(2026, 12, 2), date(2026, 9, 30)) is None


def test_debt_from_long_term_total_and_split_depreciation_add_up_within_one_filing():
    from ilovestock.providers.edgar import parse_companyfacts

    def point(value, accession="q3"):
        return filing("2024-09-30", "2024-11-01", value, accn=accession)

    def flow(value, accession="q3"):
        return filing("2024-09-30", "2024-11-01", value, start="2024-07-01", accn=accession)

    facts = payload(
        OperatingIncomeLoss=[flow(50)],
        LongTermDebt=[point(40)],
        CommercialPaper=[point(5)],
        OtherDepreciationAndAmortization=[flow(3)],
        AmortizationOfIntangibleAssets=[flow(4)],
        Liabilities=[point(90)],
        CashAndCashEquivalentsAtCarryingValue=[point(12)],
    )
    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert q.values["total_debt"] == 45
    assert q.values["depreciation_amortization"] == 7
    assert q.values["debt_upper_bound"] == 90
    assert q.values["cash_lower_bound"] == 12

    # Components from different filings never combine; a single component is only a floor.
    facts["facts"]["us-gaap"]["AmortizationOfIntangibleAssets"]["units"]["USD"] = [flow(4, "x")]
    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert "depreciation_amortization" not in q.values
    assert q.values["depreciation_amortization_lower_bound"] in (3, 4)


def test_long_term_debt_alone_is_not_total_debt():
    from ilovestock.providers.edgar import parse_companyfacts

    point = filing("2024-09-30", "2024-11-01", 40, accn="q3")
    facts = payload(
        OperatingIncomeLoss=[filing("2024-09-30", "2024-11-01", 50, start="2024-07-01", accn="q3")],
        LongTermDebt=[point],
    )
    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert "total_debt" not in q.values


def test_liabilities_bound_falls_back_to_balance_total_less_equity_of_the_same_filing():
    from ilovestock.providers.edgar import parse_companyfacts

    def point(value, accession="q3"):
        return filing("2024-09-30", "2024-11-01", value, accn=accession)

    facts = payload(
        OperatingIncomeLoss=[filing("2024-09-30", "2024-11-01", 50, start="2024-07-01", accn="q3")],
        LiabilitiesAndStockholdersEquity=[point(100)],
        StockholdersEquity=[point(70)],
        StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest=[point(65)],
    )
    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert q.values["debt_upper_bound"] == 35  # equity with NCI: the larger residual

    gaap = facts["facts"]["us-gaap"]
    del gaap["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
    gaap["StockholdersEquity"]["units"]["USD"] = [point(70, "other")]
    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert "debt_upper_bound" not in q.values


def test_combined_debt_and_current_debt_securities_are_recognized():
    from ilovestock.providers.edgar import parse_companyfacts

    def point(value):
        return filing("2024-09-30", "2024-11-01", value, accn="q3")

    facts = payload(
        OperatingIncomeLoss=[filing("2024-09-30", "2024-11-01", 50, start="2024-07-01", accn="q3")],
        DebtLongtermAndShorttermCombinedAmount=[point(70)],
        CashAndCashEquivalentsAtCarryingValue=[point(29)],
        DebtSecuritiesCurrent=[point(24)],
    )
    [q] = parse_companyfacts(facts, date(2024, 11, 2))
    assert q.values["total_debt"] == 70
    assert q.values["cash_and_short_term_investments"] == 53
