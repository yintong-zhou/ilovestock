# Proxy list with fallback: design

Date: 2026-12-02. Status: draft, awaiting user approval.

## Intent

The user wants privacy: Finviz and Yahoo should see a proxy's IP, not theirs. They paste a list of
proxy URLs in Settings. Every Finviz and Yahoo request goes through the first proxy that works.
When a proxy has problems (error, block, too slow) the next one is tried. When all of them fail,
the request goes direct. That is the user's choice: finishing the run matters more than strict
privacy.

## Goals

- A `proxies` list in config, editable in the web Settings page.
- Finviz (quote pages, screener pages) and Yahoo (`yfinance`) requests use the list in order,
  sticking to the proxy that works. On a problem: mark it bad for a while, try the next, finally
  direct.
- Each switch is logged in the error log (`ilovestock-log.csv`), so the user can see when a
  request went direct.
- Finviz quote pages are fetched by our code, with TLS verification and a timeout. The `finviz` lib
  fetches them with `verify=False` and gives no way to set a proxy. Through a third-party proxy,
  unverified TLS would let the proxy alter fundamentals, so this fix is part of the feature.

## Non-goals

- SEC EDGAR never uses the proxies. The user identifies themselves to the SEC by email anyway, and
  rotating IPs there would go against the SEC fair access policy. EDGAR's 4 req/s limit stays as
  it is.
- No `socks5://`. It needs a new dependency (`requests[socks]`). Add it if the user asks.
- No per-endpoint toggles, no CLI option for proxies (config file and Settings page only).
- No proxy health dashboard, no proxy testing button.
- No encryption of proxy credentials: they live in plain text in `config.toml`, like the rest of
  the config. The server is local and behind the PIN.

## Anti-goals

- A proxy URL's password must never appear in the error log, in exceptions shown on the page, or in
  progress text. Log the scheme, host and port only.
- A proxy problem must not change a verdict. A request that fails on every proxy and directly
  fails exactly as it does today (Fundamentals `note`, `DataError`, `FinvizError`).
- Empty or missing data is not a proxy problem: it must not trigger a switch.

## Constraints

- Default tests never touch the network: `tests/conftest.py` blocks `requests.Session.send`. The
  `fake_yf` / `fake_finviz` fixtures must keep working (`fake_finviz` patches `finviz.get_stock`,
  so the new quote fetch must be reachable by that fixture too, or the fixture must be updated).
- Config precedence and validation stay in `config.py`. Unknown keys stay errors. `config.save`
  writes through `dump()`, which today uses `repr` with quotes replaced. Proxy strings need proper
  TOML string escaping (a password may contain `"` or `\`).
- The frontend displays and collects input only. Validation lives in `config.py`.
- Web routes run in a thread pool, so the proxy state needs a lock. `yfinance` proxy config is
  process-wide (`yf.config.network.proxy`).
- `yfinance` 1.7.0 only applies `yf.config.network.proxy` when it is not `None`. Going direct after
  a proxy therefore means setting it to `{}`, not `None` (checked in `yfinance/data.py`,
  `_make_request`).

## Approaches considered

1. **A proxy manager in our code (chosen).** One small module holds the list and the state. Finviz
   and Yahoo calls go through it. It gives rotation, direct fallback, logging and EDGAR exclusion,
   and the Finviz TLS fix comes with it.
2. **`HTTPS_PROXY` environment variables.** Almost no code, but no rotation, no direct fallback,
   and EDGAR would use the proxy too. Does not meet the request.
3. **A local rotating proxy server.** Works, but it is a whole server to run for an app that makes
   one request at a time. Too much.

## Decided behavior

- **Config:** new section `[network]` with `proxies = []` (list of strings) in `config.toml`, part
  of `Config`. Each entry must be an `http://` or `https://` URL with a host. Anything else is a
  `ConfigError` with a message the page can show. Blank lines in the Settings textarea are dropped.
  An empty list means everything goes direct, exactly as today.
- **Order and stickiness:** proxies are tried in list order. The first one not in cooldown is used
  for every request until it has a problem.
- **Problem:** connection or proxy error, timeout, HTTP 403, 407 or 429, `yfinance`
  `YFRateLimitError`. Not a problem: 404, parse errors, empty data, `DataError` from our own checks.
- **On a problem:** the proxy goes into cooldown for 10 minutes (fixed constant), the same request
  is retried on the next proxy, and after the last proxy it is retried direct. If direct fails too,
  the original error surfaces as today.
- **After cooldown** the proxy is tried again, so a run returns to proxies once they recover.
- **Slow:** a timeout counts as a problem. Proxied requests use a connect/read timeout (builder
  picks the values, about 5 s connect and 20 s read).
- **Scope:** Finviz quote page, Finviz screener pages (`screener_rows`, `screener_tickers`), every
  `yfinance` call made by `YahooProvider` and by the iGrowth+ sources in `providers/plus.py`.
  EDGAR (`providers/edgar.py`) is untouched.
- **Finviz quote fetch:** our code requests `https://finviz.com/quote.ashx?t=TICKER` through the
  proxy manager (TLS verified, timeout), parses it with `lxml.html` and puts it in
  `finviz.main_func.STOCK_PAGE[ticker]`, so `finviz.get_stock()` uses it without fetching. Both
  callers (`providers/finviz.py`, `providers/plus.py`) keep popping the entry afterwards.
- **Logging:** one WARNING per switch, through `logging.getLogger(__name__)` with
  `extra={"ticker": t}` when the ticker is known. It reads like "proxy host:port failed (429),
  next: host2:port2" or "... next: direct".
- **Settings page:** a "Network" panel with a textarea (one proxy URL per line) saved with the
  existing "Save settings" button. Hint text: Finviz and Yahoo use these in order, on errors the
  next one, then direct; SEC EDGAR always goes direct. The page header no longer says the page
  only configures iGrowth Picking. `web/src/types.ts` `AppConfig` gains `proxies: string[]`.

## Calls made after the builder check (author's calls, not the user's)

- **Yahoo errors are hidden by default.** `yfinance` 1.7.0 starts with
  `yf.config.debug.hide_exceptions = True`. With that, `history()` and `info` swallow connection
  errors and HTTP 403/407 and return empty data (checked: `scrapers/history.py` around line 297).
  Inside the proxy wrapper, and only while a call runs (under the manager's lock),
  `hide_exceptions` is `False`. Network, HTTP 403/407/429 and `YFRateLimitError` exceptions count
  as proxy problems. `YFTickerMissingError` and its subclasses (missing prices, missing timezone,
  missing earnings dates) are not proxy problems: the wrapper turns them back into what callers
  get today (empty frame / `None` / empty dict). `DataError` messages and verdicts therefore stay
  the same. Tests cover a dead proxy on `history` and on `info`, and a delisted ticker.
- **A 200 block page counts as a problem.** The Finviz quote page must contain the snapshot table
  (the part `parse_snapshot` reads). If it doesn't, the fetch is a problem: switch to the next
  proxy, and after direct the Finviz fetch fails with a note (`Finviz error: ...`), so
  `CachedProvider` does not cache it. This also stops a captcha or blocked page from being cached
  as "Finviz has no data" when going direct. On screener pages, only a response that is not a
  Finviz screener page at all counts as a problem. A real screener page with zero matches, or one
  whose layout changed, stays a `FinvizError` as today and never triggers a switch, because
  retrying it on every proxy would put them all in cooldown for nothing.
- **The site at fault, not the proxies.** If the direct attempt fails the same way (network error,
  403/407/429, block page), the cooldowns set during that request are cleared, because the site
  was the problem. One bad ticker or a Finviz outage must not leave every proxy in cooldown and the
  next 10 minutes going direct.
- **An invalid `config.toml` stops the run.** The iGrowth+ paths (`api/app.py` for
  `Profile.IMPROVED`, `cli._improved`) start loading `config.toml` to get the proxies. An invalid
  file fails the run with the config error, as iGrowth Picking runs already do. It never falls back
  to direct without telling anyone. Settings-page saves are validated, so this only happens after a
  bad hand edit.

## Left to the builder

- Module name and API shape (for example `providers/proxies.py` with a `get()` for requests and a
  wrapper for `yfinance` calls). Where the list is loaded into the manager (each CLI/API run entry
  point that builds providers, from the loaded `Config`).
- Exact timeout values, and whether proxied Finviz calls share one `requests.Session`.
- How to classify `curl_cffi` errors from `yfinance` as connection or timeout problems.
- Whether `lxml` is declared in `pyproject.toml` (it is already installed as a `finviz`
  dependency; declaring an installed transitive dependency is not a new dependency).
- Tests: rotation (fails over in order, goes direct last, cooldown expiry with an injected clock,
  no switch on empty data), config validation and TOML round trip with awkward passwords, Finviz
  quote fetch uses verification and the manager, API `GET/PUT /api/config` with proxies, password
  never in log output. Web lint and build.
