import logging

import pytest
import requests
import yfinance as yf
from curl_cffi.requests import exceptions as curl_errors
from yfinance.exceptions import YFPricesMissingError, YFRateLimitError

from ilovestock import config
from ilovestock.providers import proxies

# --- config: [network] proxies


def test_proxies_default_empty(tmp_path):
    assert config.load(tmp_path / "none.toml").proxies == ()


def test_proxies_blank_lines_dropped(tmp_path):
    cfg = config.load(tmp_path / "c.toml", {"proxies": [" http://a:8080 ", "", "  "]})
    assert cfg.proxies == ("http://a:8080",)


@pytest.mark.parametrize("bad", ["socks5://h:1080", "ftp://h", "http://", "h:8080", 5])
def test_invalid_proxy_rejected(tmp_path, bad):
    with pytest.raises(config.ConfigError):
        config.load(tmp_path / "c.toml", {"proxies": [bad]})


def test_proxies_must_be_a_list(tmp_path):
    with pytest.raises(config.ConfigError):
        config.load(tmp_path / "c.toml", {"proxies": "http://a:1"})


def test_invalid_proxy_message_hides_password(tmp_path):
    with pytest.raises(config.ConfigError) as e:
        config.load(tmp_path / "c.toml", {"proxies": ["socks5://u:s3cret@h:1"]})
    assert "s3cret" not in str(e.value)


@pytest.mark.parametrize(("legacy", "source"), [("true", "sec"), ("false", "yahoo")])
def test_legacy_plus_use_sec_still_loads(tmp_path, legacy, source):
    path = tmp_path / "c.toml"
    path.write_text(f"[network]\nplus_use_sec = {legacy}\n", encoding="utf-8")
    cfg = config.load(path)
    assert cfg.plus_source == source
    config.save(cfg, path)
    assert "plus_use_sec" not in path.read_text(encoding="utf-8")
    assert config.load(path).plus_source == source


def test_unknown_plus_source_rejected(tmp_path):
    with pytest.raises(config.ConfigError, match="plus_source"):
        config.load(tmp_path / "c.toml", {"plus_source": "morningstar"})


def test_proxies_toml_round_trip(tmp_path):
    urls = ('http://u:p"a\\ss@h:8080', "https://x.example:3128")
    path = tmp_path / "c.toml"
    config.save(config.load(path, {"proxies": list(urls)}), path)
    assert config.load(path).proxies == urls


# --- proxy manager

P1, P2 = "http://p1:1", "http://p2:2"
URL = "https://finviz.com/quote.ashx"


@pytest.fixture(autouse=True)
def _reset():
    yield
    proxies.configure([])


@pytest.fixture
def now():
    return [1000.0]


def use(urls, now):
    proxies.configure(urls, clock=lambda: now[0])


def fake_get(monkeypatch, outcome):
    """outcome(proxy) -> status code or exception. Returns the list of proxies used."""
    used = []

    def get(url, proxies=None, **kw):
        p = proxies and proxies["https"]
        used.append(p)
        result = outcome(p)
        if isinstance(result, Exception):
            raise result
        r = requests.Response()
        r.status_code, r.url, r._content = result, url, b"page"
        return r

    monkeypatch.setattr("ilovestock.providers.proxies.requests.get", get)
    return used


def text(r):
    return r.text


def test_no_proxies_goes_direct(monkeypatch, now):
    use([], now)
    used = fake_get(monkeypatch, lambda p: 200)
    assert proxies.fetch(URL, text) == "page"
    assert used == [None]


def test_fails_over_in_order_then_sticks(monkeypatch, now):
    use([P1, P2], now)
    used = fake_get(monkeypatch, lambda p: requests.ConnectTimeout() if p == P1 else 200)
    proxies.fetch(URL, text)
    proxies.fetch(URL, text)
    assert used == [P1, P2, P2]


def test_status_429_is_a_problem(monkeypatch, now):
    use([P1, P2], now)
    used = fake_get(monkeypatch, lambda p: 429 if p == P1 else 200)
    assert proxies.fetch(URL, text) == "page"
    assert used == [P1, P2]


def test_status_404_is_not_a_problem(monkeypatch, now):
    use([P1, P2], now)
    used = fake_get(monkeypatch, lambda p: 404)
    with pytest.raises(requests.HTTPError):
        proxies.fetch(URL, text)
    assert used == [P1]


def test_all_fail_then_direct(monkeypatch, now):
    use([P1, P2], now)
    used = fake_get(monkeypatch, lambda p: 200 if p is None else requests.ConnectionError())
    assert proxies.fetch(URL, text) == "page"
    assert used == [P1, P2, None]


def test_cooldown_expires(monkeypatch, now):
    use([P1], now)
    used = fake_get(monkeypatch, lambda p: 429 if p == P1 and now[0] < 1500 else 200)
    proxies.fetch(URL, text)  # P1 fails, direct
    proxies.fetch(URL, text)  # P1 still cooling down
    now[0] += proxies.COOLDOWN_S
    proxies.fetch(URL, text)
    assert used == [P1, None, None, P1]


def test_block_page_is_a_problem(monkeypatch, now):
    use([P1, P2], now)
    used = fake_get(monkeypatch, lambda p: 200)

    def parse(r):
        if len(used) == 1:
            raise proxies.ProxyProblem("block page")
        return "ok"

    assert proxies.fetch(URL, parse) == "ok"
    assert used == [P1, P2]


def test_other_parse_error_propagates(monkeypatch, now):
    use([P1, P2], now)
    used = fake_get(monkeypatch, lambda p: 200)
    with pytest.raises(ValueError):
        proxies.fetch(URL, lambda r: int("x"))
    assert used == [P1]


def test_direct_failing_too_clears_cooldowns(monkeypatch, now):
    use([P1], now)
    used = fake_get(monkeypatch, lambda p: 429)
    with pytest.raises(requests.HTTPError):
        proxies.fetch(URL, text)
    with pytest.raises(requests.HTTPError):
        proxies.fetch(URL, text)
    assert used == [P1, None, P1, None]


def test_log_has_no_password(monkeypatch, now, caplog):
    use(["http://u:s3cret@h:1"], now)
    fake_get(
        monkeypatch,
        lambda p: 200 if p is None else requests.exceptions.ProxyError("http://u:s3cret@h:1"),
    )
    with caplog.at_level(logging.WARNING):
        proxies.fetch(URL, text, ticker="AAPL")
    assert "h:1" in caplog.text and "direct" in caplog.text
    assert "s3cret" not in caplog.text


def test_call_yahoo_rate_limit_fails_over(now):
    use([P1, P2], now)
    seen = []

    def read():
        seen.append(yf.config.network.proxy)
        if len(seen) == 1:
            raise YFRateLimitError()
        return "data"

    assert proxies.call_yahoo(read, None) == "data"
    assert seen == [{"http": P1, "https": P1}, {"http": P2, "https": P2}]


def test_call_yahoo_network_error_fails_over(now):
    use([P1], now)
    seen = []

    def read():
        seen.append(yf.config.network.proxy)
        if len(seen) == 1:
            raise curl_errors.ConnectionError("proxy refused")
        return "data"

    assert proxies.call_yahoo(read, None) == "data"
    assert seen == [{"http": P1, "https": P1}, {}]


def test_call_yahoo_ticker_missing_is_not_a_problem(now):
    use([P1], now)
    seen = []

    def read():
        seen.append(yf.config.network.proxy)
        raise YFPricesMissingError("XYZ", "")

    assert proxies.call_yahoo(read, "missing") == "missing"
    assert proxies.call_yahoo(read, "missing") == "missing"
    assert seen == [{"http": P1, "https": P1}] * 2  # P1 never put in cooldown


def test_call_yahoo_direct_rate_limit_raises(now):
    use([], now)

    def read():
        raise YFRateLimitError()

    with pytest.raises(YFRateLimitError):
        proxies.call_yahoo(read, None)


def test_call_yahoo_direct_network_error_is_missing(now):
    use([], now)

    def read():
        raise curl_errors.Timeout("slow")

    assert proxies.call_yahoo(read, "missing") == "missing"


def test_call_yahoo_restores_hide_exceptions(now):
    use([P1], now)
    flags = []

    def read():
        flags.append(yf.config.debug.hide_exceptions)
        raise ValueError("bug")

    with pytest.raises(ValueError):
        proxies.call_yahoo(read, None)
    assert flags == [False]
    assert yf.config.debug.hide_exceptions is True


def test_call_yahoo_direct_uses_empty_proxy(now):
    use([], now)
    seen = []
    proxies.call_yahoo(lambda: seen.append(yf.config.network.proxy), None)
    assert seen == [{}]
