# Proxy Rotation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user list proxies in Settings. Finviz and Yahoo requests go through them in order,
fail over on problems and finally connect direct. EDGAR always connects direct.

**Architecture:** One module, `providers/proxies.py`, holds the list and the per-proxy cooldowns.
It exposes `fetch()` for our `requests` calls (Finviz quote and screener pages) and `call_yahoo()`
for `yfinance` reads. The list lives in `config.toml` `[network] proxies`. Every run entry point
(CLI and API `analyze` / `screen`) loads it into the module before fetching.

**Tech Stack:** Python 3.11+, requests, yfinance 1.7.0 (curl_cffi), lxml (already installed via
finviz), FastAPI, React + TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-02-proxy-rotation-design.md`

## Global Constraints

- Schemes: `http://` and `https://` only, each URL with a host. No `socks5://`.
- Cooldown: `COOLDOWN_S = 600` (10 minutes), fixed constant.
- Proxied timeout: `TIMEOUT = (5, 20)` (connect, read, seconds).
- Problem statuses: `PROBLEM_STATUS = frozenset({403, 407, 429})`.
- EDGAR (`providers/edgar.py`) is not touched.
- Never log, raise or show a proxy URL's credentials. Use `label(url)` (`host:port`) in every
  message, and never `exc_info=True` on a proxied failure.
- Empty or missing data is never a proxy problem.
- No new dependencies. No CLI option for proxies.
- Default tests stay offline (`tests/conftest.py` blocks `requests.Session.send`).
- Do not commit: the working tree on `main` holds unrelated uncommitted work. The user commits.
- Windows Git Bash: use `.venv/Scripts/pytest.exe`, `.venv/Scripts/ruff.exe`.

## Review Focus

1. **A bad ticker or a Finviz outage must not put every proxy in cooldown.** If direct fails the
   same way, the cooldowns set during that request are cleared. Test:
   `test_direct_failing_too_clears_cooldowns` (Task 2).
2. **A screener with zero matches must not trigger a switch.** Test:
   `test_screener_zero_matches_no_switch` (Task 3).
3. **A delisted ticker on Yahoo stays "missing data", not a proxy problem**, even with
   `hide_exceptions` off. Test: `test_call_yahoo_ticker_missing_is_not_a_problem` (Task 2).
4. **A password with `"`, `\` or `@` survives a save and reload** and never appears in a
   `ConfigError` message. Tests: `test_proxies_toml_round_trip`,
   `test_invalid_proxy_message_hides_password` (Task 1).
5. **`yf.config.debug.hide_exceptions` is restored to `True`** even when the read raises, so
   non-wrapped yfinance calls behave as before. Test:
   `test_call_yahoo_restores_hide_exceptions` (Task 2).

---

### Task 1: `proxies` in Config

**Files:**
- Modify: `src/ilovestock/config.py` (TEMPLATE, `Config`, `__post_init__`, `dump`)
- Test: `tests/test_proxies.py` (new)

**Interfaces:**
- Produces: `Config.proxies: tuple[str, ...]` (default `()`), already stripped and without blank
  entries. TOML: `[network]` `proxies = [...]`.

- [ ] **Step 1: Write the failing tests** in `tests/test_proxies.py`

```python
def test_proxies_default_empty(tmp_path):
    assert config.load(tmp_path / "none.toml").proxies == ()


def test_proxies_blank_lines_dropped(tmp_path):
    cfg = config.load(tmp_path / "c.toml", {"proxies": [" http://a:8080 ", "", "  "]})
    assert cfg.proxies == ("http://a:8080",)


@pytest.mark.parametrize("bad", ["socks5://h:1080", "ftp://h", "http://", "h:8080", 5])
def test_invalid_proxy_rejected(tmp_path, bad):
    with pytest.raises(config.ConfigError):
        config.load(tmp_path / "c.toml", {"proxies": [bad]})


def test_invalid_proxy_message_hides_password(tmp_path):
    with pytest.raises(config.ConfigError) as e:
        config.load(tmp_path / "c.toml", {"proxies": ["socks5://u:s3cret@h:1"]})
    assert "s3cret" not in str(e.value)


def test_proxies_toml_round_trip(tmp_path):
    urls = ('http://u:p"a\\ss@h:8080', "https://x.example:3128")
    path = tmp_path / "c.toml"
    config.save(config.load(path, {"proxies": list(urls)}), path)
    assert config.load(path).proxies == urls
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_proxies.py -v`
Expected: FAIL (`Config` has no `proxies`, or unknown key).

- [ ] **Step 3: Implement**
- Add to `TEMPLATE`:
  ```
  [network]                # Finviz and Yahoo use these in order, then direct; SEC EDGAR always direct
  proxies = []             # e.g. ["http://user:pass@host:8080"]
  ```
- `Config.proxies: tuple[str, ...]`. In `__post_init__`, handle `proxies` before the generic
  type loop. It must be a list or tuple of `str`. Strip each entry, drop the empty ones and store
  a tuple with `object.__setattr__`. Each entry must pass `urlsplit`, with scheme in
  `("http", "https")` and a non-empty `hostname`. Otherwise raise `ConfigError(f"proxies entry
  {i}: must be an http:// or https:// URL with a host")`. Use the 1-based index, never the value.
- `dump`: write strings with `json.dumps` (a valid TOML basic string) and tuples as
  `[a, b]` of those. Keep the existing output for numbers.

- [ ] **Step 4: Run the tests and the existing config tests**

Run: `.venv/Scripts/pytest.exe tests/test_proxies.py tests/test_cli.py tests/test_api.py -v -m "not slow"`
Expected: PASS.

---

### Task 2: Proxy manager

**Files:**
- Create: `src/ilovestock/providers/proxies.py`
- Test: `tests/test_proxies.py`

**Interfaces:**
- Consumes: nothing from Task 1 (it takes plain strings).
- Produces:
  - `class ProxyProblem(Exception)`: a parser raises it when the response is not the page asked
    for (block page, captcha).
  - `configure(urls: Sequence[str], clock: Callable[[], float] = time.monotonic) -> None`:
    replaces the list and clears all cooldowns.
  - `label(url: str | None) -> str`: `"host:port"`, or `"direct"` for `None`.
  - `fetch(url: str, parse: Callable[[requests.Response], T], *, ticker: str | None = None,
    **kwargs) -> T`: GET through the candidates, returning `parse(response)`.
  - `call_yahoo(read: Callable[[], T], missing: T, *, ticker: str | None = None) -> T`.

Behavior both share:
- Candidates are the proxies not in cooldown (`clock() < bad_until`), in list order, then `None`
  (direct).
- A problem on a proxy puts it in cooldown for `COOLDOWN_S`, logs a WARNING through `logger`
  with `extra={"ticker": ticker}` and text `"Proxy %s failed (%s), next: %s"` (labels and a
  short reason such as `"429"`, `"ConnectTimeout"`, `"block page"`), then tries the next
  candidate.
- If the direct attempt hits a problem too, clear the cooldowns set during this call, then
  behave like direct does today (below).
- The module state (list, cooldowns, clock) sits behind one `threading.Lock`. `call_yahoo` holds
  it for the whole read, because yfinance's proxy setting is process-wide. Add a comment:
  `# ponytail: one Yahoo read at a time; per-session proxies if runs go parallel`.

`fetch` specifics:
- Proxied: `requests.get(url, proxies={"http": p, "https": p}, timeout=TIMEOUT, **kwargs)`.
  Direct: same call without `proxies`.
- Problem: `requests.RequestException` from the GET, a status in `PROBLEM_STATUS`, or
  `ProxyProblem` from `parse`.
- Any other non-2xx: `raise_for_status()` right away, with no failover. Any other exception from
  `parse` propagates right away.
- Direct problems raise as they would today (`HTTPError`, the requests exception, or
  `ProxyProblem`).

`call_yahoo` specifics:
- Per candidate, set `yf.config.network.proxy = {"http": p, "https": p}`, or `{}` for direct
  (`None` would keep the previous proxy). Set `yf.config.debug.hide_exceptions = False` for the
  read, and set it back to `True` in a `finally`.
- Problem: `yfinance.exceptions.YFRateLimitError`, `requests.RequestException` or
  `curl_cffi.requests.exceptions.RequestException`, unless the exception carries a `response`
  whose status is not in `PROBLEM_STATUS`.
- Not a problem, returns `missing`: any other `yfinance.exceptions.YFException` (this includes
  `YFTickerMissingError`), and HTTP errors with a status outside `PROBLEM_STATUS`. That is what
  hidden exceptions gave before.
- Direct problems: `YFRateLimitError` re-raises (as today), and other problem-class errors return
  `missing` (today yfinance hid them).

- [ ] **Step 1: Write the failing tests.** Fake `requests.get` with `monkeypatch` on
  `ilovestock.providers.proxies.requests.get`, recording the `proxies` kwarg. Drive the clock
  through `configure(..., clock=lambda: now[0])`.

```python
def test_no_proxies_goes_direct(): ...            # calls == [None]
def test_fails_over_in_order_then_sticks():       # p1 timeout, p2 ok -> next call uses p2 first
    assert used == ["http://p1:1", "http://p2:2", "http://p2:2"]
def test_status_429_is_a_problem_404_is_not():    # 404 raises HTTPError at once, no failover
def test_all_fail_then_direct():                  # used == [p1, p2, None]
def test_cooldown_expires():                      # advance clock 600 s -> p1 tried again
def test_block_page_is_a_problem():               # parse raises ProxyProblem on p1 -> p2
def test_direct_failing_too_clears_cooldowns():   # p1 429, direct 429 -> next call tries p1 first
def test_log_has_no_password(caplog):             # "http://u:s3cret@h:1" fails
    assert "s3cret" not in caplog.text and "h:1" in caplog.text
def test_call_yahoo_rate_limit_fails_over():      # read raises YFRateLimitError on p1, returns on p2
def test_call_yahoo_ticker_missing_is_not_a_problem():  # YFPricesMissingError -> missing, p1 not in cooldown
def test_call_yahoo_restores_hide_exceptions():   # read raises ValueError -> propagates, flag back True
def test_call_yahoo_direct_uses_empty_proxy():    # yf.config.network.proxy == {} during direct read
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_proxies.py -v`
Expected: FAIL (`ModuleNotFoundError: ilovestock.providers.proxies`).

- [ ] **Step 3: Implement `providers/proxies.py`** with the interfaces and rules above. Use an
  autouse fixture in the test file that calls `configure([])` after each test, so state does not
  leak.

- [ ] **Step 4: Run the tests**

Run: `.venv/Scripts/pytest.exe tests/test_proxies.py -v`
Expected: PASS.

---

### Task 3: Finviz through the manager, with TLS verified

**Files:**
- Modify: `src/ilovestock/providers/finviz.py` (new `get_stock`, `FinvizProvider.fundamentals`
  at :138-144, `screener_rows` at :183, `screener_tickers` at :219)
- Modify: `src/ilovestock/providers/plus.py:460-466` (`finviz_data` uses `finviz.get_stock`)
- Modify: `tests/conftest.py:84-85` (`fake_finviz` patches
  `ilovestock.providers.finviz.get_stock`), `tests/test_providers.py:163, 300, 419-425`,
  `tests/test_plus_provider.py:152` (patch the new function, or keep patching the lib and the
  quote fetch, whichever keeps each test's intent)
- Test: `tests/test_providers.py`

**Interfaces:**
- Consumes: `proxies.fetch`, `proxies.ProxyProblem` (Task 2).
- Produces: `providers.finviz.get_stock(ticker: str) -> dict`. It fetches
  `https://finviz.com/quote.ashx` with `params={"t": ticker}` and `headers={"User-Agent": UA}`
  through `proxies.fetch`. The parser checks the page: `lxml.html.fromstring(text)` must contain
  `td.snapshot-td2` cells, otherwise `ProxyProblem("Finviz quote page has no snapshot table
  (blocked or changed)")`. It stores the tree in `finviz.main_func.STOCK_PAGE[ticker]`, returns
  the lib's `finviz.get_stock(ticker)`, and pops the entry in a `finally`.

- [ ] **Step 1: Write the failing tests** in `tests/test_providers.py`

```python
def test_quote_fetch_verifies_tls_and_has_timeout(monkeypatch):
    # fake requests.get records kwargs; minimal page with one td.snapshot-td2 row
    assert "verify" not in kw or kw["verify"] is True
    assert kw["timeout"] == proxies.TIMEOUT
    assert ticker not in finviz.finviz.main_func.STOCK_PAGE  # popped


def test_quote_block_page_sets_note_not_cached(monkeypatch, tmp_path):
    # no proxies, direct returns a page without td.snapshot-td2
    f = CachedProvider(FinvizProvider(fake_yahoo), cache_dir=tmp_path).fundamentals("AAPL")
    assert "Finviz error" in f.note  # and nothing written to the cache dir for that day


def test_screener_zero_matches_no_switch(monkeypatch):
    # proxies ["http://p1:1"]; p1 returns a real screener page with zero rows
    with pytest.raises(FinvizError):
        list(finviz.screener_rows(url))
    # p1 not in cooldown: the next fetch still goes through p1 first
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_providers.py -v -m "not slow"`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement**
- `get_stock` as in Interfaces. `FinvizProvider.fundamentals` and `plus.py` `finviz_data` call it
  and drop their own `STOCK_PAGE.pop`.
- `screener_rows` and `screener_tickers` fetch each page with `proxies.fetch(url, parse,
  params={"r": row}, headers={"User-Agent": UA})`. In `parse`, raise `ProxyProblem` only when the
  response is not a Finviz screener page at all. Pick a marker that is present in
  `tests/fixtures/finviz_screener_*.html` and check it on every recorded page. Every existing
  `FinvizError` check keeps raising `FinvizError`.
- Update the fixtures and tests listed in Files so the suite passes offline.

- [ ] **Step 4: Run the provider, screener and plus tests**

Run: `.venv/Scripts/pytest.exe tests/test_providers.py tests/test_screener.py tests/test_plus_provider.py tests/test_plus_pipeline.py -v -m "not slow"`
Expected: PASS, including `test_finviz_accepts_every_generated_filter`.

---

### Task 4: Yahoo through the manager

**Files:**
- Modify: `src/ilovestock/providers/yahoo.py:61-95` (`history`, `fundamentals`)
- Modify: `src/ilovestock/providers/plus.py:336-338` (`history`), `:430-475` (`_observe` reads)
- Test: `tests/test_providers.py`, `tests/test_plus_provider.py`

**Interfaces:**
- Consumes: `proxies.call_yahoo(read, missing, ticker=...)` (Task 2).

- [ ] **Step 1: Write the failing tests**

```python
def test_yahoo_history_fails_over_on_dead_proxy(monkeypatch, fake_yf):
    # proxies ["http://p1:1"]; first history() call raises curl_cffi ConnectionError, second returns data
    assert not df.empty and calls_proxy == [{"http": "http://p1:1", "https": "http://p1:1"}, {}]

def test_yahoo_delisted_still_data_error(monkeypatch, fake_yf):
    # history() raises YFPricesMissingError -> DataError("XYZ: no prices from Yahoo") as today
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_providers.py -v -m "not slow" -k yahoo`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement**. Wrap each network read in `call_yahoo`, keeping today's result on
  "missing":
  - `YahooProvider.history`: `t.history(...)` with `missing=pd.DataFrame()`. `history_metadata`
    is read after it (it comes from the same response).
  - `YahooProvider.fundamentals`: `quarterly_income_stmt` (missing `pd.DataFrame()`), `info`
    (missing `{}`), `calendar` (missing `{}`), one `call_yahoo` each.
  - `PlusSources.history`: `quote.history(...)` with `missing=pd.DataFrame()`.
  - `PlusSources._observe`: inside `fetch(label, read)`, call `proxies.call_yahoo(read, None,
    ticker=ticker)`. The existing `except Exception` stays, and the Finviz read is already proxied
    by Task 3, so leave that one unwrapped.

- [ ] **Step 4: Run the provider and plus tests**

Run: `.venv/Scripts/pytest.exe tests/test_providers.py tests/test_plus_provider.py tests/test_plus_pipeline.py -v -m "not slow"`
Expected: PASS.

---

### Task 5: Entry points, API and Settings page

**Files:**
- Modify: `src/ilovestock/cli.py` (`analyze` near :151, `screen` near :265)
- Modify: `src/ilovestock/api/app.py` (`analyze` near :398, `screen` near :475)
- Modify: `web/src/types.ts:246` (`AppConfig.proxies: string[]`), `web/src/pages/Settings.tsx`
- Modify: `CLAUDE.md` (one line under the providers list)
- Test: `tests/test_api.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `Config.proxies` (Task 1), `proxies.configure` (Task 2).

- [ ] **Step 1: Write the failing tests**

```python
# test_api.py
def test_config_proxies_round_trip(client):
    r = client.put("/api/config", json={**client.get("/api/config").json(),
                                         "proxies": ["http://a:1", ""]})
    assert r.status_code == 200 and r.json()["proxies"] == ["http://a:1"]
    assert client.put("/api/config", json={**r.json(), "proxies": ["socks5://a:1"]}).status_code == 422

def test_run_loads_proxies(client, monkeypatch):
    # spy on proxies.configure; POST /api/analyze (and /api/screen) -> called with the config's list,
    # also for the iGrowth+ profile
```

```python
# test_cli.py
def test_invalid_config_stops_improved_run(...):
    # config.toml with proxies = ["socks5://x:1"]; `analyze --profile improved AAPL` exits non-zero
    # with the config error and makes no request
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/Scripts/pytest.exe tests/test_api.py tests/test_cli.py -v -m "not slow" -k "proxies or improved_run"`
Expected: FAIL.

- [ ] **Step 3: Implement**
- In each of the four entry points, inside the existing `try` that maps `ConfigError`, before any
  fetch and for every profile: `proxies.configure(cfgmod.load(<config path>).proxies)`.
- `types.ts`: `proxies: string[]` on `AppConfig`.
- `Settings.tsx`: a `Panel` titled `Network` between the config groups and the Save button, with
  a `Field` labeled `Proxies (one URL per line)` and the hint `Finviz and Yahoo use these in order;
  on errors the next one, then a direct connection. SEC EDGAR always connects directly.` Use a
  `<textarea className={inputClass} rows={4}>` with value `cfg.proxies.join('\n')` and
  `onChange` → `proxies: e.target.value.split('\n')` (the server drops blank lines). Change the
  header copy to `Configure iGrowth Picking and the network here. The iGrowth+ profile rules live
  in <code>strategies.toml</code>.`
- `CLAUDE.md`, providers list: `providers/proxies.py`: config `[network] proxies` for Finviz and
  Yahoo, in order with a 10-minute cooldown on failures, then direct; EDGAR always direct.

- [ ] **Step 4: Run the tests and the web checks**

Run: `.venv/Scripts/pytest.exe tests/test_api.py tests/test_cli.py -v -m "not slow"` and
`cd web && npm run lint && npm run build`
Expected: PASS; lint and build clean.

---

### Task 6: Full verification

- [ ] **Step 1:** `.venv/Scripts/pytest.exe -m "not slow"`. Expected: all pass (404 or more before
  this work, plus the new tests).
- [ ] **Step 2:** `.venv/Scripts/ruff.exe check .` and `.venv/Scripts/ruff.exe format --check .`.
  Expected: clean.
- [ ] **Step 3:** `cd web && npm run lint && npm run build`. Expected: clean.
- [ ] **Step 4:** Ask the user before any live check through a real proxy. Live Finviz and Yahoo
  requests need their OK.
