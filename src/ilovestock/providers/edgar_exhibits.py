"""Read explicitly labelled quarterly diluted shares from SEC earnings exhibits."""

import math
import re
from datetime import date, datetime

import lxml.html
from lxml.etree import ParserError

from ilovestock.providers.edgar import DilutedShares

_DATE = r"[A-Za-z]+\s+[0-9]{1,2},\s*[0-9]{4}"
_NUMBER = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?")
_MISSING = {"—", "–", "-", "n/a"}
_SHARES_HEADER = "shares used in computing earnings per share"
_DILUTED_LABEL = (
    "weighted-average number of shares used in calculation of diluted earnings per share"
)


def _text(node) -> str:
    return " ".join(node.text_content().replace("\u200b", "").split()).casefold()


def _date(value: str) -> date:
    return datetime.strptime(re.sub(r",\s*", ", ", value), "%B %d, %Y").date()


def _periods(rows: list[list[str]], text: str) -> tuple[date, date, int] | None:
    if len(rows) < 2:
        return None
    header = rows[0]
    try:
        if header[0] == "three months ended":
            dates = rows[1]
            if header in (["three months ended"], ["three months ended", "twelve months ended"]):
                if len(dates) == 2 * len(header) and all(re.fullmatch(_DATE, v) for v in dates):
                    return _date(dates[0]), _date(dates[1]), len(dates)
        else:
            dates = re.findall(rf"\bthree and twelve months ended ({_DATE})\b", text)
            if len(set(dates)) == 1:
                latest = _date(dates[0])
                prior = latest.replace(year=latest.year - 1)
                current_year, prior_year = f"{latest:%y}", f"{prior:%y}"
                if header == [
                    f"4q{current_year}",
                    f"4q{prior_year}",
                    f"fy{current_year}",
                    f"fy{prior_year}",
                ]:
                    return latest, prior, 4
    except ValueError:
        return None
    return None


def _diluted_row(rows: list[list[str]], columns: int) -> list[str] | None:
    matches = [
        row[1:]
        for i, row in enumerate(rows)
        if row[0] == _DILUTED_LABEL
        or (
            row[0] == "diluted"
            and i >= 2
            and rows[i - 1][0] == "basic"
            and rows[i - 2][0].rstrip(":") == _SHARES_HEADER
        )
    ]
    if (
        len(matches) == 1
        and len(matches[0]) == columns
        and _NUMBER.fullmatch(matches[0][0])
        and all(_NUMBER.fullmatch(value) or value in _MISSING for value in matches[0][1:])
    ):
        return matches[0]
    return None


def _share_scale(table) -> int | None:
    nearby = table.xpath(
        "./preceding-sibling::*[position() <= 3] | "
        "parent::div/preceding-sibling::*[position() <= 2]"
    )
    for node in reversed(nearby):
        note = _text(node)
        if "number of shares, which are reflected in thousands" in note:
            return 1_000
        scales = [
            scale
            for name, scale in (("thousands", 1_000), ("millions", 1_000_000))
            if re.search(
                rf"\bin {name}, except per share (?:data|amounts)\b(?![, ]+(?:and|or)\b)", note
            )
        ]
        if scales:
            return scales[0] if len(scales) == 1 else None
    return None


def diluted_shares_from_exhibit(html: str, expected_end: date, url: str) -> DilutedShares | None:
    try:
        page = lxml.html.fromstring(html)
    except (ParserError, ValueError):
        return None
    text = _text(page)
    matches = set()
    for table in page.xpath(".//table"):
        rows = [
            [cell for node in row.xpath("./td|./th") if (cell := _text(node))]
            for row in table.xpath("./tr|./thead/tr|./tbody/tr")
        ]
        rows = [row for row in rows if row]
        periods = _periods(rows, text)
        if periods is None:
            continue
        latest, prior, columns = periods
        if abs((latest - expected_end).days) > 7 or not 350 <= (latest - prior).days <= 380:
            continue
        amounts = _diluted_row(rows, columns)
        if amounts is None:
            continue
        scale = _share_scale(table)
        if scale is None:
            continue
        current_shares = float(amounts[0].replace(",", "")) * scale
        prior_shares = (
            None if amounts[1] in _MISSING else float(amounts[1].replace(",", "")) * scale
        )
        if (
            not math.isfinite(current_shares)
            or current_shares <= 0
            or (prior_shares is not None and (not math.isfinite(prior_shares) or prior_shares <= 0))
        ):
            continue
        precision = max(
            scale * 10 ** -len(amount.partition(".")[2])
            for amount in amounts[:2]
            if amount not in _MISSING
        )
        prior_end = (
            prior if prior_shares is not None and rows[0][0] == "three months ended" else None
        )
        matches.add(DilutedShares(latest, current_shares, url, prior_end, prior_shares, precision))
    return next(iter(matches)) if len(matches) == 1 else None
