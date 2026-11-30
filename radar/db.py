"""SQLite schema for prices, fundamentals, signals, and backtests.

Tables that later stages fill are created now so the daily job and the
dashboard share one database from the start. Scoring code is not in this module.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

OPEN = "open"
TARGET_HIT = "target_hit"
STOP_HIT = "stop_hit"
THESIS_DETERIORATED = "thesis_deteriorated"
EXPIRED = "expired"
SIGNAL_STATUSES = (OPEN, TARGET_HIT, STOP_HIT, THESIS_DETERIORATED, EXPIRED)


def utc_now() -> datetime:
    """Naive UTC timestamp. SQLite does not preserve timezone objects reliably."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Constituent(Base):
    """Current ASX200 member. Historical membership is not available from this table."""

    __tablename__ = "constituents"

    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    company_name: Mapped[str] = mapped_column(String(200))
    gics_sector: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class PriceBar(Base):
    __tablename__ = "price_bars"
    __table_args__ = (
        UniqueConstraint("ticker", "bar_date", "source", name="uq_price_bar"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    bar_date: Mapped[date] = mapped_column(Date, index=True)
    open: Mapped[float | None] = mapped_column(Float, nullable=True)
    high: Mapped[float | None] = mapped_column(Float, nullable=True)
    low: Mapped[float | None] = mapped_column(Float, nullable=True)
    close: Mapped[float] = mapped_column(Float)
    adj_close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="yfinance")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class PriceSync(Base):
    """Coverage of the last successful price download for a ticker and source."""

    __tablename__ = "price_sync"
    __table_args__ = (UniqueConstraint("ticker", "source", name="uq_price_sync"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(32))
    coverage_start: Mapped[date] = mapped_column(Date)
    coverage_end: Mapped[date] = mapped_column(Date)
    last_fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class FundamentalSnapshotRow(Base):
    """Fundamentals as they were fetched on `available_at`.

    A row may be used for an as-of date only when available_at <= that date.
    Yahoo's live `.info` payload is stamped with the fetch date, so it cannot
    satisfy a backtest date in the past.
    """

    __tablename__ = "fundamental_snapshots"
    __table_args__ = (
        UniqueConstraint("ticker", "available_at", "source", name="uq_fundamental_snapshot"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    available_at: Mapped[date] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String(32))
    company_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(80), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_cap: Mapped[float | None] = mapped_column(Float, nullable=True)
    roe: Mapped[float | None] = mapped_column(Float, nullable=True)
    operating_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    debt_to_equity: Mapped[float | None] = mapped_column(Float, nullable=True)
    interest_cover: Mapped[float | None] = mapped_column(Float, nullable=True)
    free_cash_flow: Mapped[float | None] = mapped_column(Float, nullable=True)
    revenue_growth: Mapped[float | None] = mapped_column(Float, nullable=True)
    eps_growth: Mapped[float | None] = mapped_column(Float, nullable=True)
    forward_pe: Mapped[float | None] = mapped_column(Float, nullable=True)
    trailing_pe: Mapped[float | None] = mapped_column(Float, nullable=True)
    peg: Mapped[float | None] = mapped_column(Float, nullable=True)
    fcf_yield: Mapped[float | None] = mapped_column(Float, nullable=True)
    dividend_yield: Mapped[float | None] = mapped_column(Float, nullable=True)
    payout_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_mean_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    analyst_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_earnings_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    beta: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_confidence: Mapped[str] = mapped_column(String(16))
    scaled_fields: Mapped[list] = mapped_column(JSON, default=list)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class RegimeRow(Base):
    __tablename__ = "regimes"

    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    label: Mapped[str] = mapped_column(String(16))
    breadth: Mapped[float | None] = mapped_column(Float, nullable=True)
    index_close: Mapped[float | None] = mapped_column(Float, nullable=True)
    above_ma50: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    above_ma200: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    momentum_3m: Mapped[float | None] = mapped_column(Float, nullable=True)
    momentum_6m: Mapped[float | None] = mapped_column(Float, nullable=True)
    realised_vol: Mapped[float | None] = mapped_column(Float, nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class ScoreRow(Base):
    __tablename__ = "scores"
    __table_args__ = (UniqueConstraint("as_of", "ticker", name="uq_score"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    regime: Mapped[str] = mapped_column(String(16))
    composite: Mapped[float] = mapped_column(Float)
    trend: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality: Mapped[float | None] = mapped_column(Float, nullable=True)
    growth: Mapped[float | None] = mapped_column(Float, nullable=True)
    valuation: Mapped[float | None] = mapped_column(Float, nullable=True)
    income: Mapped[float | None] = mapped_column(Float, nullable=True)
    analyst: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_penalty: Mapped[float] = mapped_column(Float, default=0)
    low_data_confidence: Mapped[bool] = mapped_column(Boolean, default=False)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    opened_on: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(32), default=OPEN, index=True)
    regime: Mapped[str] = mapped_column(String(16))
    composite: Mapped[float] = mapped_column(Float)
    score_bucket: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Copied from the latest backtest when the alert is sent. Null until calibrated.
    hit_rate_at_alert: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_label_at_alert: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(80), nullable=True)
    entry_price: Mapped[float] = mapped_column(Float)
    entry_low: Mapped[float] = mapped_column(Float)
    entry_high: Mapped[float] = mapped_column(Float)
    target_price: Mapped[float] = mapped_column(Float)
    stop_price: Mapped[float] = mapped_column(Float)
    reward_risk: Mapped[float | None] = mapped_column(Float, nullable=True)
    thesis_json: Mapped[list] = mapped_column(JSON, default=list)
    risks_json: Mapped[list] = mapped_column(JSON, default=list)
    closed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    close_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    close_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class SignalMark(Base):
    """Daily mark of an open signal: price, score, and results versus entry and the index."""

    __tablename__ = "signal_marks"
    __table_args__ = (UniqueConstraint("signal_id", "as_of", name="uq_signal_mark"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"), index=True)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    price: Mapped[float] = mapped_column(Float)
    composite: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    index_return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class AlertLog(Base):
    """One row per channel per market date. A second run the same day finds this and does not resend."""

    __tablename__ = "alert_log"
    __table_args__ = (UniqueConstraint("run_date", "channel", name="uq_alert_run_channel"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_date: Mapped[date] = mapped_column(Date, index=True)
    channel: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    payload_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    years: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="running")
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)
    summary_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class BacktestObservation(Base):
    __tablename__ = "backtest_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("backtest_runs.id"), index=True)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    composite: Mapped[float] = mapped_column(Float)
    bucket: Mapped[str] = mapped_column(String(16))
    forward_6m: Mapped[float | None] = mapped_column(Float, nullable=True)
    forward_12m: Mapped[float | None] = mapped_column(Float, nullable=True)
    index_forward_6m: Mapped[float | None] = mapped_column(Float, nullable=True)
    index_forward_12m: Mapped[float | None] = mapped_column(Float, nullable=True)


class BucketStat(Base):
    """Hit rate measured for one score bucket. Confidence labels are stored only after this exists."""

    __tablename__ = "bucket_stats"
    __table_args__ = (UniqueConstraint("run_id", "bucket", name="uq_bucket_stat"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("backtest_runs.id"), index=True)
    bucket: Mapped[str] = mapped_column(String(16))
    sample_size: Mapped[int] = mapped_column(Integer)
    hit_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_return_12m: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_index_return_12m: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_label: Mapped[str | None] = mapped_column(String(16), nullable=True)


def build_engine(url: str):
    """Create an engine and, for SQLite, ensure the file's folder exists."""
    if url.startswith("sqlite:///"):
        location = url[len("sqlite:///") :]
        if location and location != ":memory:" and not location.startswith("file:"):
            Path(location).parent.mkdir(parents=True, exist_ok=True)
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


def init_db(engine) -> None:
    Base.metadata.create_all(engine)


def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def table_names(engine) -> set[str]:
    from sqlalchemy import inspect

    return set(inspect(engine).get_table_names())
