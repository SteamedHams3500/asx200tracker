"""Read and write price bars and fundamental snapshots."""

from __future__ import annotations

from datetime import date, datetime

import math

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from radar.data.prices import PRICE_COLUMNS, empty_price_frame
from radar.data.types import FundamentalSnapshot
from radar.db import FundamentalSnapshotRow, PriceBar, PriceSync, utc_now


def load_prices(
    session: Session,
    ticker: str,
    start: date,
    end: date,
    source: str,
) -> pd.DataFrame:
    rows = session.scalars(
        select(PriceBar)
        .where(
            PriceBar.ticker == ticker,
            PriceBar.source == source,
            PriceBar.bar_date >= start,
            PriceBar.bar_date <= end,
        )
        .order_by(PriceBar.bar_date)
    ).all()
    if not rows:
        return empty_price_frame()
    frame = pd.DataFrame(
        {
            "open": [row.open for row in rows],
            "high": [row.high for row in rows],
            "low": [row.low for row in rows],
            "close": [row.close for row in rows],
            "adj_close": [row.adj_close for row in rows],
            "volume": [row.volume for row in rows],
        },
        index=pd.Index([row.bar_date for row in rows], name="date"),
    )
    return frame.loc[:, list(PRICE_COLUMNS)]


def load_sync(session: Session, ticker: str, source: str) -> PriceSync | None:
    return session.scalar(select(PriceSync).where(PriceSync.ticker == ticker, PriceSync.source == source))


def store_prices(
    session: Session,
    ticker: str,
    frame: pd.DataFrame,
    source: str,
    *,
    coverage_start: date,
    coverage_end: date,
    fetched_at: datetime | None = None,
) -> int:
    """Upsert bars and widen the recorded coverage window. Returns rows written."""
    fetched_at = fetched_at or utc_now()
    rows = _price_rows(ticker, frame, source, fetched_at)
    if rows:
        statement = insert(PriceBar)
        statement = statement.on_conflict_do_update(
            index_elements=["ticker", "bar_date", "source"],
            set_={
                "open": statement.excluded.open,
                "high": statement.excluded.high,
                "low": statement.excluded.low,
                "close": statement.excluded.close,
                "adj_close": statement.excluded.adj_close,
                "volume": statement.excluded.volume,
                "fetched_at": statement.excluded.fetched_at,
            },
        )
        for start_index in range(0, len(rows), 300):
            session.execute(statement, rows[start_index : start_index + 300])

    existing = load_sync(session, ticker, source)
    if existing is not None:
        coverage_start = min(coverage_start, existing.coverage_start)
        coverage_end = max(coverage_end, existing.coverage_end)
    sync_stmt = insert(PriceSync)
    sync_stmt = sync_stmt.on_conflict_do_update(
        index_elements=["ticker", "source"],
        set_={
            "coverage_start": sync_stmt.excluded.coverage_start,
            "coverage_end": sync_stmt.excluded.coverage_end,
            "last_fetched_at": sync_stmt.excluded.last_fetched_at,
        },
    )
    session.execute(
        sync_stmt,
        [
            {
                "ticker": ticker,
                "source": source,
                "coverage_start": coverage_start,
                "coverage_end": coverage_end,
                "last_fetched_at": fetched_at,
            }
        ],
    )
    return len(rows)


def load_latest_fundamental(
    session: Session,
    ticker: str,
    as_of: date,
    source: str,
) -> FundamentalSnapshot | None:
    """Latest snapshot whose fetch date is on or before `as_of`. Later fetches are invisible."""
    row = session.scalar(
        select(FundamentalSnapshotRow)
        .where(
            FundamentalSnapshotRow.ticker == ticker,
            FundamentalSnapshotRow.source == source,
            FundamentalSnapshotRow.available_at <= as_of,
        )
        .order_by(FundamentalSnapshotRow.available_at.desc())
    )
    if row is None:
        return None
    return _snapshot_from_row(row, as_of)


def store_fundamental(session: Session, snapshot: FundamentalSnapshot, fetched_at: datetime | None = None) -> None:
    if snapshot.available_at is None:
        raise ValueError("Refusing to cache a snapshot with no available_at")
    fetched_at = fetched_at or utc_now()
    payload = _fundamental_payload(snapshot, fetched_at)
    statement = insert(FundamentalSnapshotRow)
    statement = statement.on_conflict_do_update(
        index_elements=["ticker", "available_at", "source"],
        set_={key: getattr(statement.excluded, key) for key in payload if key not in {"ticker", "available_at", "source"}},
    )
    session.execute(statement, [payload])


def _price_rows(ticker: str, frame: pd.DataFrame, source: str, fetched_at: datetime) -> list[dict]:
    rows: list[dict] = []
    if frame is None or frame.empty:
        return rows
    for bar_date, row in frame.iterrows():
        close = _optional_float(row["close"])
        adj_close = _optional_float(row["adj_close"])
        if close is None or adj_close is None:
            continue
        rows.append(
            {
                "ticker": ticker,
                "bar_date": _as_date(bar_date),
                "open": _optional_float(row["open"]),
                "high": _optional_float(row["high"]),
                "low": _optional_float(row["low"]),
                "close": close,
                "adj_close": adj_close,
                "volume": _optional_float(row["volume"]),
                "source": source,
                "fetched_at": fetched_at,
            }
        )
    return rows


def _fundamental_payload(snapshot: FundamentalSnapshot, fetched_at: datetime) -> dict:
    return {
        "ticker": snapshot.ticker,
        "available_at": snapshot.available_at,
        "source": snapshot.source,
        "company_name": snapshot.company_name,
        "sector": snapshot.sector,
        "currency": snapshot.currency,
        "price": snapshot.price,
        "market_cap": snapshot.market_cap,
        "roe": snapshot.roe,
        "operating_margin": snapshot.operating_margin,
        "debt_to_equity": snapshot.debt_to_equity,
        "interest_cover": snapshot.interest_cover,
        "free_cash_flow": snapshot.free_cash_flow,
        "revenue_growth": snapshot.revenue_growth,
        "eps_growth": snapshot.eps_growth,
        "forward_pe": snapshot.forward_pe,
        "trailing_pe": snapshot.trailing_pe,
        "peg": snapshot.peg,
        "fcf_yield": snapshot.fcf_yield,
        "dividend_yield": snapshot.dividend_yield,
        "payout_ratio": snapshot.payout_ratio,
        "target_mean_price": snapshot.target_mean_price,
        "analyst_count": snapshot.analyst_count,
        "next_earnings_date": snapshot.next_earnings_date,
        "beta": snapshot.beta,
        "data_confidence": snapshot.data_confidence,
        "scaled_fields": list(snapshot.scaled_fields),
        "raw_json": _json_safe(snapshot.raw or {}),
        "fetched_at": fetched_at,
    }


def _snapshot_from_row(row: FundamentalSnapshotRow, as_of: date) -> FundamentalSnapshot:
    scaled = tuple(row.scaled_fields or [])
    return FundamentalSnapshot(
        ticker=row.ticker,
        as_of=as_of,
        available_at=row.available_at,
        source=row.source,
        company_name=row.company_name,
        sector=row.sector,
        currency=row.currency,
        price=row.price,
        market_cap=row.market_cap,
        roe=row.roe,
        operating_margin=row.operating_margin,
        debt_to_equity=row.debt_to_equity,
        interest_cover=row.interest_cover,
        free_cash_flow=row.free_cash_flow,
        revenue_growth=row.revenue_growth,
        eps_growth=row.eps_growth,
        forward_pe=row.forward_pe,
        trailing_pe=row.trailing_pe,
        peg=row.peg,
        fcf_yield=row.fcf_yield,
        dividend_yield=row.dividend_yield,
        payout_ratio=row.payout_ratio,
        target_mean_price=row.target_mean_price,
        analyst_count=row.analyst_count,
        next_earnings_date=row.next_earnings_date,
        beta=row.beta,
        scaled_fields=scaled,
        raw=row.raw_json or {},
        fetched_at=row.fetched_at,
    )


def _json_safe(value: object) -> object:
    """SQLite JSON cannot store datetimes or NaN. Keep the raw payload anyway."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return pd.Timestamp(value).date()


def _optional_float(value: object) -> float | None:
    if value is None or value is pd.NA:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    return float(value)
