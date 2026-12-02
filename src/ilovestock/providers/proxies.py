"""Proxies for Finviz and Yahoo (config `[network] proxies`), for privacy.

Requests use the proxies in list order. A proxy with a problem (network error, timeout,
403/407/429, a block page) cools down for COOLDOWN_S and the next one is tried; after the last
one the request goes direct. If direct fails the same way, the site was at fault: the cooldowns
set by that request are cleared. SEC EDGAR never comes here: the user identifies themselves to
the SEC by email anyway, and rotating IPs there would break its fair access policy.
Credentials never reach a log line: proxies are named by `label()`.
"""

import logging
import threading
import time
from collections.abc import Callable, Sequence
from typing import TypeVar
from urllib.parse import urlsplit

import requests
import yfinance as yf
from curl_cffi.requests import exceptions as curl_errors
from yfinance.exceptions import YFException, YFRateLimitError

COOLDOWN_S = 600.0
TIMEOUT = (5, 20)  # connect, read (seconds): slower than this counts as a problem
PROBLEM_STATUS = frozenset({403, 407, 429})

logger = logging.getLogger(__name__)
T = TypeVar("T")

_lock = threading.Lock()  # web routes run in a thread pool
# ponytail: one Yahoo read at a time; per-session proxies if runs go parallel
_yahoo_lock = threading.Lock()  # yfinance's proxy and exception settings are process-wide
_proxies: tuple[str, ...] = ()
_bad_until: dict[str, float] = {}
_clock: Callable[[], float] = time.monotonic


class ProxyProblem(Exception):
    """The response is not the page asked for (block page, captcha)."""


def configure(urls: Sequence[str], clock: Callable[[], float] = time.monotonic) -> None:
    """Replace the proxy list and clear every cooldown."""
    global _proxies, _clock
    with _lock:
        _proxies, _clock = tuple(urls), clock
        _bad_until.clear()


def label(url: str | None) -> str:
    """host:port of a proxy URL, never its credentials."""
    if url is None:
        return "direct"
    u = urlsplit(url)
    return f"{u.hostname}:{u.port}" if u.port else u.hostname or "?"


def _candidates() -> list[str | None]:
    with _lock:
        now = _clock()
        return [p for p in _proxies if _bad_until.get(p, 0.0) <= now] + [None]


def _failed(proxy: str, nxt: str | None, reason: str, ticker: str | None) -> None:
    with _lock:
        _bad_until[proxy] = _clock() + COOLDOWN_S
    logger.warning(
        "Proxy %s failed (%s), next: %s", label(proxy), reason, label(nxt), extra={"ticker": ticker}
    )


def _site_at_fault(marked: list[str]) -> None:
    with _lock:
        for p in marked:
            _bad_until.pop(p, None)


def fetch(
    url: str, parse: Callable[[requests.Response], T], *, ticker: str | None = None, **kwargs
) -> T:
    """GET through the proxies, then direct; returns parse(response).

    parse raises ProxyProblem for a page that is not the one asked for. Any other non-2xx
    status or parse error is the site's answer: it propagates without trying another proxy.
    """
    candidates = _candidates()
    marked: list[str] = []
    for proxy, nxt in zip(candidates, [*candidates[1:], None], strict=True):
        route = {"proxies": {"http": proxy, "https": proxy}} if proxy else {}
        problem: Exception | requests.Response
        try:
            response = requests.get(url, timeout=TIMEOUT, **route, **kwargs)
        except requests.RequestException as e:
            problem, reason = e, type(e).__name__  # the message may quote the proxy URL
        else:
            if response.status_code in PROBLEM_STATUS:
                problem, reason = response, str(response.status_code)
            else:
                response.raise_for_status()
                try:
                    return parse(response)
                except ProxyProblem as e:
                    problem, reason = e, str(e)
        if proxy is None:
            _site_at_fault(marked)
            if isinstance(problem, requests.Response):
                problem.raise_for_status()
            raise problem
        _failed(proxy, nxt, reason, ticker)
        marked.append(proxy)
    raise AssertionError("unreachable: direct always returns or raises")


def _status(exc: Exception) -> int | None:
    return getattr(getattr(exc, "response", None), "status_code", None)


def _is_problem(exc: Exception) -> bool:
    if isinstance(exc, YFRateLimitError):
        return True
    if isinstance(exc, requests.RequestException | curl_errors.RequestException):
        status = _status(exc)
        return status is None or status in PROBLEM_STATUS
    return False


def call_yahoo(read: Callable[[], T], missing: T, *, ticker: str | None = None) -> T:
    """Run a yfinance read through the proxies, then direct.

    yfinance hides network errors as empty data by default, so they are shown while `read`
    runs and sorted here: network, 403/407/429 and rate limits are proxy problems; missing
    tickers and other Yahoo errors return `missing`, which is what hidden errors gave before.
    """
    with _yahoo_lock:
        candidates = _candidates()
        marked: list[str] = []
        for proxy, nxt in zip(candidates, [*candidates[1:], None], strict=True):
            # {} and not None: yfinance keeps the last proxy when the setting is None
            yf.config.network.proxy = {"http": proxy, "https": proxy} if proxy else {}
            yf.config.debug.hide_exceptions = False
            try:
                return read()
            except Exception as e:
                if not _is_problem(e):
                    if isinstance(e, YFException) or _status(e) is not None:
                        return missing
                    raise
                problem = e
            finally:
                yf.config.debug.hide_exceptions = True
            if proxy is None:
                _site_at_fault(marked)
                if isinstance(problem, YFRateLimitError):
                    raise problem
                return missing
            _failed(proxy, nxt, type(problem).__name__, ticker)
            marked.append(proxy)
        raise AssertionError("unreachable: direct always returns or raises")
