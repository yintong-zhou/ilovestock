from datetime import date

import pytest


@pytest.mark.parametrize(
    ("html", "period", "shares", "prior", "precision"),
    [
        (
            """<div>Number of shares, which are reflected in thousands</div>
            <div><table>
            <tr><td>Three Months Ended</td><td>Twelve Months Ended</td></tr>
            <tr><td>September 26, 2026</td><td>September 27, 2025</td>
                <td>September 26, 2026</td><td>September 27, 2025</td></tr>
            <tr><td>Earnings per share</td></tr>
            <tr><td>Diluted</td><td>2.10</td><td>1.85</td><td>8.98</td><td>7.46</td></tr>
            <tr><td>Shares used in computing earnings per share</td></tr>
            <tr><td>Basic</td><td>14,570,195</td><td>14,815,307</td>
                <td>14,661,935</td><td>14,948,500</td></tr>
            <tr><td>Diluted</td><td>14,630,318</td><td>14,863,609</td>
                <td>14,720,306</td><td>15,004,697</td></tr></table></div>""",
            date(2026, 9, 30),
            14_630_318_000,
            14_863_609_000,
            1_000,
        ),
        (
            """<p>Results for the three and twelve months ended July 31, 2026.</p>
            <p>(unaudited) in millions, except per share data.</p>
            <table><tr><td>4Q26</td><td>4Q25</td><td>FY26</td><td>FY25</td></tr>
            <tr><td>Weighted-average number of shares used in calculation
                of diluted earnings per share</td>
                <td>24.9</td><td>25.2</td><td>25.0</td><td>25.3</td></tr></table>""",
            date(2026, 7, 31),
            24_900_000,
            25_200_000,
            100_000,
        ),
    ],
)
def test_exhibit_reads_the_quarterly_diluted_share_denominator(
    html, period, shares, prior, precision
):
    from ilovestock.providers.edgar_exhibits import diluted_shares_from_exhibit

    evidence = diluted_shares_from_exhibit(html, period, "https://www.sec.gov/filing")
    assert (evidence.shares, evidence.year_ago_shares) == (shares, prior)
    assert evidence.share_precision == precision
    assert (
        diluted_shares_from_exhibit(html, date(2026, 3, 31), "https://www.sec.gov/filing") is None
    )
    assert (
        diluted_shares_from_exhibit(
            html.replace("Three Months Ended", "Six Months Ended").replace("4Q25", "3Q25"),
            period,
            "https://www.sec.gov/filing",
        )
        is None
    )


@pytest.mark.parametrize("yahoo_end", [date(2026, 9, 30), None])
def test_edgar_finds_the_earnings_exhibit_available_before_the_session(
    tmp_path, monkeypatch, yahoo_end
):
    from ilovestock.providers.edgar import EdgarProvider

    accession = "0000001234-26-000010"
    directory = "/Archives/edgar/data/1234/000000123426000010/"
    path = directory + "results.htm"
    exhibit = """<p>In millions, except per share data.</p>
        <p>In thousands, except per share data.</p>
        <table><tr><td>Three Months Ended</td></tr>
        <tr><td>September 30, 2026</td><td>September 30, 2025</td></tr>
        <tr><td>Weighted-average number of shares used in calculation
            of diluted earnings per share</td>
            <td>111</td><td>100</td></tr></table>"""
    fetched = []

    def download(url, _agent):
        if url.endswith("/company_tickers_exchange.json"):
            return {"fields": ["ticker", "cik"], "data": [["TEST", 1234]]}
        if "/companyfacts/" in url:
            return {
                "facts": {
                    "us-gaap": {
                        "Revenues": {
                            "units": {
                                "USD": [
                                    {
                                        "start": "2026-07-01",
                                        "end": "2026-09-30",
                                        "filed": "2026-11-02",
                                        "form": "10-Q",
                                        "accn": accession,
                                        "val": 100_000,
                                    }
                                ]
                            }
                        }
                    }
                }
            }
        assert url.endswith("/submissions/CIK0000001234.json")
        return {
            "filings": {
                "recent": {
                    "form": ["8-K", "8-K", "8-K"],
                    "items": ["2.02", "1.01", "2.02,9.01"],
                    "filingDate": ["2026-12-02", "2026-11-03", "2026-11-02"],
                    "accessionNumber": ["0000001234-26-000012", "0000001234-26-000011", accession],
                }
            },
        }

    def download_html(url, _agent):
        fetched.append(url)
        if url.endswith(accession + "-index.htm"):
            return {
                "html": f'<table><tr><td>2</td><td></td><td><a href="{path}">Release</a></td>'
                "<td>EX-99.1</td></tr></table>"
            }
        assert url == "https://www.sec.gov" + path
        return {"html": exhibit}

    monkeypatch.setattr("ilovestock.providers.edgar._download", download)
    monkeypatch.setattr("ilovestock.providers.edgar._download_html", download_html)
    provider = EdgarProvider("iLoveStock dev@example.com", tmp_path)
    result = provider.diluted_shares("TEST", date(2026, 12, 2), yahoo_end)
    assert (result.shares, result.year_ago_shares) == (111_000, 100_000)
    assert result.filing_url == "https://www.sec.gov" + path
    assert fetched == [f"https://www.sec.gov{directory}{accession}-index.htm", result.filing_url]
