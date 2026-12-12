"""Local web API: thin layer over the core, plus the PIN gate. Serves the built frontend.

Listens on 127.0.0.1 only (see cli.serve). Every /api route except the PIN ones needs a session.
The PIN is set in the terminal by `ilovestock serve`, never over HTTP.
"""

import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, PrivateAttr

from ilovestock import config as cfgmod
from ilovestock import (
    errorlog,
    history,
    inputs,
    market_calendar,
    pdf,
    portfolio,
    screener,
    watchlist,
)
from ilovestock.analysis import Progress, analyze_many
from ilovestock.api.pin import PinError, PinStore, Sessions, Throttle
from ilovestock.eta import estimate_eta
from ilovestock.export import SOURCES, data_date, plus_sources
from ilovestock.models import DISCLAIMER, CriterionResult, TickerAnalysis, Verdict
from ilovestock.plus import PlusRun, Sources, run_plus
from ilovestock.providers import finviz, proxies
from ilovestock.providers.base import MarketDataProvider
from ilovestock.providers.cache import DEFAULT_CACHE_DIR, CachedProvider
from ilovestock.providers.yahoo import YahooProvider
from ilovestock.strategy_config import LABELS, Profile, StrategySettings, load_strategies
from ilovestock.strategy_runs import ArchivedAnalysis, clear_analyses, read_analyses, save_run

SESSION_HEADER = "X-Session-Token"
WEB_DIST = Path(__file__).resolve().parents[1] / "static"  # built by `npm run build` in web/
MAX_TICKERS = inputs.MAX_TICKERS  # ponytail: synchronous request; background job if lists grow
MAX_BODY = 64 * 1024  # every request body here is small: tickers, config, a note
logger = logging.getLogger(__name__)


Pin = Annotated[str, Field(pattern=r"^\d{4,8}$")]  # checked before any PBKDF2 work
JobKind = Literal["analyze", "screen"]


class PinIn(BaseModel):
    pin: Pin


class PinChange(BaseModel):
    current_pin: Pin
    new_pin: Pin


class PinStatus(BaseModel):
    configured: bool
    unlocked: bool


class CurrentMethods(BaseModel):
    entry_mode: str
    growth_basis: str

    @classmethod
    def from_config(cls, cfg: cfgmod.Config) -> "CurrentMethods":
        return cls(entry_mode=cfg.entry_mode, growth_basis=cfg.growth_basis)


class RunOptions(BaseModel):
    run_id: UUID | None = None
    profile: Profile | None = None
    entry_mode: str | None = None
    growth_basis: str | None = None

    def resolve(self, settings: StrategySettings) -> tuple[Profile, dict[str, str | None]]:
        profile, growth_basis = settings.resolve(self.profile, self.growth_basis)
        if profile == Profile.IMPROVED and (
            self.entry_mode is not None or growth_basis is not None
        ):
            raise cfgmod.ConfigError(
                "Entry point and Growth basis are available with iGrowth Picking"
            )
        return profile, {"entry_mode": self.entry_mode, "growth_basis": growth_basis}


class AnalyzeIn(RunOptions):
    tickers: list[str] = Field(default_factory=list)
    finviz_url: str | None = None
    allow_missing: bool = False


class AnalyzeOut(BaseModel):
    disclaimer: str
    sources: list[str]
    data_date: str
    finviz_warning: str
    results: list[TickerAnalysis]
    profile: Profile = Profile.CURRENT
    improved: PlusRun | None = None
    methods: CurrentMethods | None = None


class ScreenIn(RunOptions):
    max: int = Field(screener.DEFAULT_RESULTS, ge=1, le=screener.MAX_RESULTS)
    include_large: bool = False
    # iGrowth+ sample for this run; None keeps strategies.toml
    sample_prefilter: bool | None = None
    sample_per_band: int | None = Field(None, ge=1, le=100)


class ProgressOut(BaseModel):
    text: str  # the phase and where it is, e.g. "Checking fundamentals: ABC (12 of 87)"
    done: int
    total: int  # 0: not known yet
    started_at: float | None = None
    eta_seconds: float | None = None
    _phase: tuple[float, int] | None = PrivateAttr(default=None)


class Running(BaseModel):
    """Latest step of the screen and of the analysis running now, polled by the page."""

    screen: ProgressOut | None = None
    analyze: ProgressOut | None = None


@dataclass
class ActiveRun:
    kind: JobKind
    step: ProgressOut | None = None
    stopping: bool = False


class RunStopped(Exception):
    """Unwind a run at its next progress checkpoint."""


class LogRow(BaseModel):
    """One row of the error log (errorlog.FIELDS)."""

    time: str
    level: str
    where: str
    ticker: str
    message: str
    details: str


class LogOut(BaseModel):
    path: str
    rows: list[LogRow]  # newest first


class HistoryRow(BaseModel):
    """One saved analysis of one ticker: history.py's row dict."""

    id: str
    analyzed_at: str
    data_date: str | None
    ticker: str
    profile: Literal[Profile.CURRENT] = Profile.CURRENT
    verdict: Verdict
    price: float | None
    entry: float | None
    stop: float | None
    target: float | None
    shares: int | None
    reasons: list[str]
    criteria: list[CriterionResult]
    note: str
    edited_at: str | None


class DeleteIn(BaseModel):
    ids: list[str] = Field(min_length=1)  # the analyses ticked on the page; MAX_BODY: ~4,000 ids


class PositionSizeIn(BaseModel):
    shares: float = Field(strict=True, gt=0, allow_inf_nan=False)
    average_price: float = Field(strict=True, gt=0, allow_inf_nan=False)


class PositionIn(PositionSizeIn):
    ticker: str


class PdfIn(BaseModel):
    title: Literal["History", "Watchlist"]
    ids: list[str] = Field(min_length=1, max_length=1000)  # the analyses shown on the page


class ScreenOut(BaseModel):
    disclaimer: str
    finviz_warning: str
    screened_on: str
    include_large: bool  # the Market cap rule was skipped
    candidates: int
    passed: int
    errors: list[str]
    hits: list[screener.ScreenHit]
    profile: Profile = Profile.CURRENT
    improved: PlusRun | None = None
    methods: CurrentMethods | None = None


def create_app(
    pin_path: Path | None = None,
    config_path: Path | None = None,
    provider: MarketDataProvider | None = None,
    static_dir: Path = WEB_DIST,
    history_path: Path | None = None,
    watchlist_path: Path | None = None,
    log_path: Path | None = None,
    clock: Callable[[], float] = time.monotonic,
    wall: Callable[[], float] = time.time,
    plus_provider: Sources | None = None,
) -> FastAPI:
    # Keep the application origin free of the interactive docs' CDN scripts.
    app = FastAPI(title="ilovestock", description=DISCLAIMER, docs_url=None, redoc_url=None)
    strategy_path = (config_path or cfgmod.CONFIG_PATH).with_name("strategies.toml")
    runs_path = strategy_path.with_name("strategy-runs")

    def improved_source(cfg: cfgmod.Config, settings: StrategySettings, rules: dict) -> Sources:
        if plus_provider is not None:
            return plus_provider
        from ilovestock.providers.plus import PlusSources

        if cfg.plus_source != "yahoo" and not settings.sec_user_agent:
            raise cfgmod.ConfigError(
                "To use SEC EDGAR with iGrowth+, add your contact email in Settings."
            )
        return PlusSources(
            settings.sec_user_agent,
            DEFAULT_CACHE_DIR / "3q-plus",
            rules=rules,
            use_sec=cfg.plus_source == "sec",
        )

    def archive_strategy(payload: dict) -> None:
        try:
            save_run(runs_path, payload, datetime.now())
        except OSError as e:
            logger.exception("Could not save the strategy run")
            raise HTTPException(500, f"Could not save the strategy run in {runs_path}") from e

    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]
    )  # blocks DNS-rebinding pages from reaching the local API

    @app.middleware("http")
    async def small_bodies(request: Request, call_next):
        # The server reads exactly Content-Length bytes, so that header bounds the body. A chunked
        # body has no length up front: refused (fetch() always sends Content-Length here).
        if "transfer-encoding" in request.headers:
            return PlainTextResponse("Length required", status_code=411)
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return PlainTextResponse("Request too large", status_code=413)
        return await call_next(request)

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        # Reject requests from other browser origins. The Vite dev proxy keeps the origin equal.
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
            return PlainTextResponse("Cross-origin request refused", status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    pins = PinStore(pin_path) if pin_path else PinStore()
    sessions, throttle = Sessions(), Throttle()
    provider = provider or CachedProvider(finviz.FinvizProvider(YahooProvider()))
    cfg_path = config_path or cfgmod.CONFIG_PATH
    portfolio_path = cfg_path.with_name("portfolio.json")
    log_file = log_path or errorlog.LOG_PATH
    # ponytail: one slot per kind; two analyses at once (two tabs) show the latest step of either
    running: dict[JobKind, ProgressOut | None] = {"screen": None, "analyze": None}
    app.state.running = running
    active_runs: dict[tuple[str | None, UUID], ActiveRun] = {}
    run_lock = threading.Lock()

    def session_token(request: Request) -> str | None:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        return token if scheme.lower() == "bearer" and token else None

    @contextmanager
    def report(kind: JobKind, request: Request, run_id: UUID | None) -> Iterator[Progress]:
        """Publish progress and check for Stop between steps of a tracked run."""
        last = None
        started_at = wall()
        phase: tuple[float, int] | None = None
        key = (session_token(request), run_id) if run_id is not None else None
        job = None
        if key is not None:
            with run_lock:
                if key in active_runs:
                    raise HTTPException(409, "Run is already active")
                job = ActiveRun(kind)
                active_runs[key] = job

        def update(text: str, done: int, total: int) -> None:
            nonlocal last, phase
            with run_lock:
                if job is not None and job.stopping:
                    raise RunStopped
                if total == 0:
                    phase = None
                elif total > 0 and (phase is None or phase[1] != total):
                    phase = (clock(), total)
                last = ProgressOut(text=text, done=done, total=total, started_at=started_at)
                last._phase = phase
                running[kind] = last
                if job is not None:
                    job.step = last

        try:
            if job is not None:
                update("Starting…", 0, 0)
            yield update
        finally:
            with run_lock:
                if running[kind] is last:
                    running[kind] = None
                # Close the cancellation window before the route saves results.
                stopped = key is not None and active_runs.pop(key).stopping
            if stopped:
                raise HTTPException(409, "Run stopped")

    def login(response: Response) -> None:
        response.headers[SESSION_HEADER] = sessions.new()

    pin_lock = threading.Lock()  # PIN verification, session issuance and rotation are atomic

    def check_pin(pin: str) -> None:
        # check + verify + count as one step, so parallel guesses can't slip past the throttle.
        # ponytail: the lockout is global; every local client is 127.0.0.1, so a local process
        # can keep it engaged (it could also just stop the server). Per-client limits need clients
        # that can be told apart.
        if wait := throttle.wait_seconds():
            raise HTTPException(429, f"Too many attempts. Try again in {wait} s.")
        if not pins.verify(pin):
            throttle.failed()
            raise HTTPException(401, "Wrong PIN")
        throttle.succeeded()

    def session(request: Request) -> None:
        if not sessions.valid(session_token(request)):
            raise HTTPException(401, "Locked")

    @app.get("/api/pin/status")
    def pin_status(request: Request) -> PinStatus:
        return PinStatus(
            configured=pins.configured(), unlocked=sessions.valid(session_token(request))
        )

    @app.post("/api/pin/unlock", status_code=204)
    def pin_unlock(body: PinIn, response: Response) -> None:
        with pin_lock:
            check_pin(body.pin)
            login(response)

    @app.post("/api/pin/lock", status_code=204)
    def lock_session(request: Request) -> None:
        with pin_lock:
            sessions.revoke(session_token(request))

    @app.post("/api/pin/change", status_code=204)
    def pin_change(body: PinChange, request: Request, response: Response) -> None:
        with pin_lock:
            session(request)
            check_pin(body.current_pin)
            try:
                pins.set(body.new_pin)
            except PinError as e:
                raise HTTPException(422, str(e)) from e
            sessions.clear()
            login(response)

    @app.get("/api/config", dependencies=[Depends(session)])
    def get_config() -> cfgmod.Config:
        try:
            return cfgmod.load(cfg_path)
        except cfgmod.ConfigError as e:
            raise HTTPException(422, str(e)) from e

    # Config and history edits come in as dicts: config.py and history.py check them with messages
    # the page can show (Pydantic's 422 detail is a list). Responses are typed.
    @app.put("/api/config", dependencies=[Depends(session)])
    def put_config(values: dict) -> cfgmod.Config:
        try:
            cfg = cfgmod.load(cfg_path, values)
        except (cfgmod.ConfigError, TypeError) as e:
            raise HTTPException(422, str(e)) from e
        cfgmod.save(cfg, cfg_path)
        return cfg

    @app.get("/api/strategies", dependencies=[Depends(session)])
    def strategies() -> dict:
        try:
            cfg = cfgmod.load(cfg_path)
        except (cfgmod.ConfigError, OSError):
            # Keep the strategy catalog available if iGrowth Picking's config is invalid.
            cfg = None
        try:
            settings = load_strategies(
                strategy_path, sec_contact_email=cfg.sec_contact_email if cfg else ""
            )
        except cfgmod.ConfigError as e:
            raise HTTPException(422, str(e)) from e
        default_profile, growth_basis = settings.resolve(None)
        default_methods = (
            CurrentMethods(entry_mode=cfg.entry_mode, growth_basis=growth_basis or cfg.growth_basis)
            if cfg
            else None
        )
        try:
            universe = settings.improved["universe"]
            plus_sample = {k: universe[k] for k in ("sample_prefilter", "sample_per_band")}
        except cfgmod.ConfigError:
            plus_sample = None  # an iGrowth+ run reports the invalid setting
        return {
            "default_profile": default_profile,
            "profiles": LABELS,
            "edgar_configured": plus_provider is not None or bool(settings.sec_user_agent),
            "plus_source": cfg.plus_source if cfg else "yahoo",
            "default_methods": default_methods,
            "plus_sample": plus_sample,
        }

    @app.post("/api/analyze", dependencies=[Depends(session)])
    def analyze(body: AnalyzeIn, request: Request) -> AnalyzeOut:
        with report("analyze", request, body.run_id) as progress:
            try:
                base_config = cfgmod.load(cfg_path)
                proxies.configure(base_config.proxies)  # every profile, before any fetch
                settings = load_strategies(
                    strategy_path, sec_contact_email=base_config.sec_contact_email
                )
                profile, overrides = body.resolve(settings)
                parameters = settings.parameters(profile)
                cfg = cfgmod.load(cfg_path, overrides) if profile != Profile.IMPROVED else None
                if body.allow_missing and profile != Profile.CURRENT:
                    raise ValueError("Allow missing is available with iGrowth Picking")
                tickers = [inputs.normalize(t) for t in body.tickers]
                if body.finviz_url:
                    tickers = inputs.merge(
                        tickers,
                        finviz.screener_tickers(
                            body.finviz_url,
                            MAX_TICKERS,
                            before_page=lambda: progress("Importing tickers from Finviz", 0, 0),
                        ),
                    )
            except finviz.FinvizError as e:
                logger.exception("Finviz import failed: %s", e)
                raise HTTPException(422, str(e)) from e
            except (cfgmod.ConfigError, ValueError) as e:  # the user's input: shown, not logged
                raise HTTPException(422, str(e)) from e
            if not tickers:
                raise HTTPException(422, "No tickers: enter at least one ticker or a Finviz URL")
            if len(tickers) > MAX_TICKERS:
                raise HTTPException(422, f"Too many tickers ({len(tickers)}): max {MAX_TICKERS}")
            try:
                today = market_calendar.market_now().date()
                improved = None
                if profile == Profile.CURRENT:
                    results = analyze_many(
                        tickers, provider, cfg, today, body.allow_missing, progress
                    )
                else:
                    improved = run_plus(
                        improved_source(base_config, settings, parameters),
                        parameters,
                        fill_from_sec=base_config.plus_source == "auto",
                        tickers=tickers,
                        progress=progress,
                    )
                    results = []
            except (cfgmod.ConfigError, ValueError) as e:
                raise HTTPException(422, str(e)) from e
            except RunStopped:
                raise
            except Exception as e:
                label = "iGrowth+ data" if profile == Profile.IMPROVED else "Benchmark data"
                logger.exception("%s not available: %s", label, e)
                raise HTTPException(502, f"{label} not available: {e}") from e
        out = AnalyzeOut(
            disclaimer=DISCLAIMER,
            sources=plus_sources(improved, finviz_import=bool(body.finviz_url))
            if improved
            else SOURCES,
            data_date=improved.as_of.isoformat() if improved else data_date(results),
            finviz_warning=finviz.WARNING
            if not improved or improved.fundamentals_source == "sec" or body.finviz_url
            else "",
            results=results,
            profile=profile,
            improved=improved,
            methods=CurrentMethods.from_config(cfg) if profile == Profile.CURRENT else None,
        )
        if profile == Profile.CURRENT:
            history.append(results, datetime.now(), history_path)
        else:
            archive_strategy({"operation": "analyze", **out.model_dump(mode="json")})
        return out

    @app.post("/api/screen", dependencies=[Depends(session)])
    def screen(body: ScreenIn, request: Request) -> ScreenOut:
        today = market_calendar.market_now().date()
        # ponytail: synchronous like /api/analyze; the config's max_candidates bound it
        with report("screen", request, body.run_id) as progress:
            try:
                base_config = cfgmod.load(cfg_path)
                proxies.configure(base_config.proxies)  # every profile, before any fetch
                settings = load_strategies(
                    strategy_path, sec_contact_email=base_config.sec_contact_email
                )
                profile, overrides = body.resolve(settings)
                sample = body.model_dump(
                    include={"sample_prefilter", "sample_per_band"}, exclude_none=True
                )
                if sample and profile != Profile.IMPROVED:
                    raise cfgmod.ConfigError("Sample settings are available with iGrowth+")
                parameters = settings.parameters(profile, {"universe": sample})
                if body.include_large and profile != Profile.CURRENT:
                    raise cfgmod.ConfigError("Include large is available with iGrowth Picking")
                improved = None
                methods = None
                if profile == Profile.IMPROVED:
                    improved = run_plus(
                        improved_source(base_config, settings, parameters),
                        parameters,
                        fill_from_sec=base_config.plus_source == "auto",
                        max_results=body.max,
                        progress=progress,
                    )
                    result = screener.ScreenResult(
                        improved.universe_size,
                        sum(
                            row.scorecard is not None
                            and row.scorecard.tier in ("PRIMARY", "SECONDARY")
                            for row in improved.results
                        ),
                        [row.ticker for row in improved.results if row.error],
                        [],
                    )
                else:
                    cfg = cfgmod.load(cfg_path, overrides)
                    methods = CurrentMethods.from_config(cfg)
                    result = screener.screen(
                        provider,
                        cfg,
                        today,
                        body.max,
                        progress=progress,
                        include_large=body.include_large,
                    )
            except (cfgmod.ConfigError, ValueError) as e:
                raise HTTPException(422, str(e)) from e
            except finviz.FinvizError as e:
                logger.exception("Screen failed: %s", e)
                raise HTTPException(422, str(e)) from e
            except RunStopped:
                raise
            except Exception as e:
                logger.exception("Screen failed: %s", e)
                label = "iGrowth+ data" if profile == Profile.IMPROVED else "Finviz screener"
                raise HTTPException(502, f"{label} not available: {e}") from e
        out = ScreenOut(
            disclaimer=DISCLAIMER,
            finviz_warning=finviz.WARNING,
            screened_on=improved.as_of.isoformat() if improved else today.isoformat(),
            include_large=body.include_large,
            profile=profile,
            improved=improved,
            methods=methods,
            **vars(result),
        )
        if profile != Profile.CURRENT:
            archive_strategy({"operation": "screen", **out.model_dump(mode="json")})
        return out

    @app.post("/api/progress/{run_id}/stop", status_code=204, dependencies=[Depends(session)])
    def stop_run(run_id: UUID, request: Request) -> None:
        with run_lock:
            job = active_runs.get((session_token(request), run_id))
            if job is None:
                raise HTTPException(404, "Run is no longer active")
            job.stopping = True

    @app.get("/api/progress", dependencies=[Depends(session)])
    def progress(request: Request, run_id: UUID | None = None) -> Running:
        def with_eta(step: ProgressOut | None) -> ProgressOut | None:
            if step is None:
                return None
            started = step._phase[0] if step._phase is not None else None
            return step.model_copy(
                update={"eta_seconds": estimate_eta(started, clock(), step.done, step.total)}
            )

        with run_lock:
            if run_id is not None:
                job = active_runs.get((session_token(request), run_id))
                return Running(**({job.kind: with_eta(job.step)} if job else {}))
            return Running(**{kind: with_eta(step) for kind, step in running.items()})

    @app.get("/api/log", dependencies=[Depends(session)])
    def log_rows() -> LogOut:
        return LogOut(path=str(log_file), rows=errorlog.read(log_file))

    @app.get("/api/log/csv", dependencies=[Depends(session)])
    def log_csv() -> FileResponse:
        if not log_file.exists():
            raise HTTPException(404, "No problems logged")
        return FileResponse(log_file, media_type="text/csv", filename="ilovestock-log.csv")

    @app.get("/api/history", dependencies=[Depends(session)])
    def history_rows() -> list[HistoryRow]:
        return history.read(history_path)

    @app.get("/api/history/archived", dependencies=[Depends(session)])
    def archived_history(evaluation: bool = False) -> list[ArchivedAnalysis]:
        return read_analyses(runs_path, evaluation=evaluation)

    @app.patch("/api/history/{row_id}", dependencies=[Depends(session)])
    def history_edit(row_id: str, changes: dict) -> HistoryRow:
        try:
            return history.update(row_id, changes, history_path)
        except history.HistoryError as e:
            raise HTTPException(422, str(e)) from e
        except KeyError as e:
            raise HTTPException(404, "Analysis not found in the history") from e

    @app.delete("/api/history/{row_id}", status_code=204, dependencies=[Depends(session)])
    def history_delete(row_id: str) -> None:
        try:
            history.delete(history_path, ids=[row_id])
        except KeyError as e:
            raise HTTPException(404, "Analysis not found in the history") from e

    @app.delete("/api/history", status_code=204, dependencies=[Depends(session)])
    def history_delete_ticker(ticker: str) -> None:
        history.delete(history_path, ticker=ticker.upper())

    @app.post("/api/history/delete", status_code=204, dependencies=[Depends(session)])
    def history_delete_many(body: DeleteIn) -> None:
        try:  # all or nothing: one unknown id (deleted elsewhere) deletes none
            history.delete(history_path, ids=body.ids)
        except KeyError as e:
            raise HTTPException(404, "Analysis not found in the history: reload the page") from e

    @app.post("/api/history/clear", status_code=204, dependencies=[Depends(session)])
    def history_clear() -> None:
        try:
            history.clear(history_path)
            clear_analyses(runs_path)
        except (OSError, history.HistoryError) as e:
            logger.warning("Could not clear the analysis history", exc_info=True)
            raise HTTPException(409, "Could not clear all saved analyses. Reload and retry.") from e

    @app.post("/api/history/pdf", dependencies=[Depends(session)])
    def history_pdf(body: PdfIn) -> Response:
        if len(set(body.ids)) < len(body.ids):
            raise HTTPException(422, "Each analysis can appear only once")
        by_id = {r["id"]: r for r in history.read(history_path)}
        if missing := [i for i in body.ids if i not in by_id]:  # deleted since the page loaded
            raise HTTPException(404, f"Not in the history, reload the page: {', '.join(missing)}")
        rows = [by_id[i] for i in body.ids]
        return Response(pdf.render(rows, body.title, datetime.now()), media_type="application/pdf")

    @app.get("/api/portfolio", dependencies=[Depends(session)])
    def portfolio_read() -> list[portfolio.Position]:
        return portfolio.read(portfolio_path)

    @app.post("/api/portfolio", status_code=201, dependencies=[Depends(session)])
    def portfolio_add(body: PositionIn) -> list[portfolio.Position]:
        try:
            return portfolio.save(portfolio_path, portfolio.Position(**body.model_dump()))
        except portfolio.PositionExists as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.put("/api/portfolio/{ticker}", dependencies=[Depends(session)])
    def portfolio_edit(ticker: str, body: PositionSizeIn) -> list[portfolio.Position]:
        try:
            return portfolio.save(
                portfolio_path, portfolio.Position(ticker, **body.model_dump()), edit=True
            )
        except KeyError as e:
            raise HTTPException(404, "Position no longer in the portfolio") from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.delete("/api/portfolio/{ticker}", dependencies=[Depends(session)])
    def portfolio_remove(ticker: str) -> list[portfolio.Position]:
        try:
            return portfolio.remove(portfolio_path, ticker)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    # Each route returns the whole list: the page shows exactly what is on disk.
    @app.get("/api/watchlist", dependencies=[Depends(session)])
    def watchlist_read() -> list[str]:
        try:
            return watchlist.read(watchlist_path)
        except ValueError as e:  # a bad line written by hand
            raise HTTPException(422, str(e)) from e

    @app.put("/api/watchlist/{ticker}", dependencies=[Depends(session)])
    def watchlist_add(ticker: str) -> list[str]:
        try:
            return watchlist.add(ticker, watchlist_path)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.delete("/api/watchlist/{ticker}", dependencies=[Depends(session)])
    def watchlist_remove(ticker: str) -> list[str]:
        try:
            return watchlist.remove(ticker, watchlist_path)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")
    else:

        @app.get("/", response_class=PlainTextResponse)
        def not_built() -> str:
            return "Frontend not built: run `npm install && npm run build` in web/."

    return app
