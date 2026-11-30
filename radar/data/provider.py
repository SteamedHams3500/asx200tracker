"""Data provider interface and the cached implementation every later stage calls.

Look-ahead rule: current vendor fundamentals are stamped with the market date
of the fetch. A request for an earlier as-of date may use only snapshots whose
available_at is on or before that date. If none exist, the result is an empty
low-confidence snapshot and the network is not called. Calling the network
would return today's figures and leak them into the backtest.
"""

from __future__ import annotations

import logging
import time
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

import pandas as pd

from radar.calendar import market_today
from radar.config import AppConfig
from radar.data import cache
from radar.data.normalize import normalize_fundamentals
from radar.data.prices import standardize_prices
from radar.data.types import FundamentalSnapshot, empty_snapshot
from radar.errors import ConfigError, DataProviderError

logger = logging.getLogger(__name__)

# Below this, a payload is treated as a failed fetch (Yahoo sometimes returns {}).
_MIN_FIELDS_TO_CACHE = 3


class MarketSource(Protocol):
    """The swappable vendor. Implementations may talk to Yahoo, EODHD, or a fake."""

    def fetch_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Daily bars covering start..end inclusive. Empty frame if the ticker has none."""

    def fetch_fundamentals_raw(self, ticker: str) -> dict:
        """Current fundamentals. This payload is NOT valid for dates before the fetch."""


class DataProvider(Protocol):
    def get_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """OHLCV indexed by session date. No rows after `end`."""

    def get_fundamentals(self, ticker: str, as_of: date) -> FundamentalSnapshot:
        """Fundamentals knowable on `as_of`. Missing fields are None, never an exception."""


class CachedDataProvider:
    """Cache-aside provider. One bad ticker raises DataProviderError; it does not invent data."""

    def __init__(
        self,
        session_factory,
        source: MarketSource,
        config: AppConfig,
        *,
        source_name: str = "yfinance",
        now=None,
    ) -> None:
        self._sessions = session_factory
        self._source = source
        self._config = config
        self._source_name = source_name
        self._now = now or (lambda: datetime.now(timezone.utc))

    def get_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        if end < start:
            raise ValueError("end is before start")
        with self._sessions() as session:
            cached = cache.load_prices(session, ticker, start, end, self._source_name)
            meta = cache.load_sync(session, ticker, self._source_name)
            coverage = None
            if meta is not None:
                coverage = (meta.coverage_start, meta.coverage_end, meta.last_fetched_at)
            if self._prices_are_fresh(coverage, start, end):
                return cached

        try:
            downloaded = self._call_with_retries(
                lambda: self._source.fetch_prices(ticker, start, end),
                f"prices {ticker}",
            )
            frame = standardize_prices(downloaded, self._config.market.timezone)
            frame = frame[(frame.index >= start) & (frame.index <= end)]
        except (ValueError, ConfigError):
            raise
        except Exception as exc:
            if not cached.empty:
                logger.warning("Price fetch failed for %s; using cache. %s", ticker, exc)
                return cached
            raise DataProviderError(f"No prices for {ticker} between {start} and {end}") from exc

        with self._sessions() as session:
            cache.store_prices(
                session,
                ticker,
                frame,
                self._source_name,
                coverage_start=start,
                coverage_end=end,
                fetched_at=self._fetched_at(),
            )
            session.commit()
            return cache.load_prices(session, ticker, start, end, self._source_name)

    def get_fundamentals(self, ticker: str, as_of: date) -> FundamentalSnapshot:
        today = self._market_today()
        if as_of > today:
            raise ValueError(f"as_of {as_of} is after the market date {today}")

        with self._sessions() as session:
            cached = cache.load_latest_fundamental(session, ticker, as_of, self._source_name)

        # A past date must not trigger a live fetch. Live payloads are about today.
        if as_of < today:
            return cached if cached is not None else empty_snapshot(ticker, as_of, self._source_name)

        if cached is not None and cached.fetched_at is not None:
            age = self._fetched_at() - cached.fetched_at
            if age <= timedelta(hours=self._config.data.fundamentals_ttl_hours):
                return cached

        try:
            raw = self._call_with_retries(
                lambda: self._source.fetch_fundamentals_raw(ticker),
                f"fundamentals {ticker}",
            )
        except (ValueError, ConfigError):
            raise
        except Exception as exc:
            if cached is not None:
                logger.warning("Fundamental fetch failed for %s; using cache. %s", ticker, exc)
                return cached
            logger.warning("Fundamental fetch failed for %s and nothing is cached. %s", ticker, exc)
            return empty_snapshot(ticker, as_of, self._source_name)

        snapshot = normalize_fundamentals(
            ticker,
            raw if isinstance(raw, dict) else {},
            as_of=as_of,
            available_at=today,
            source=self._source_name,
            tz_name=self._config.market.timezone,
            debt_to_equity_is_percent=self._config.data.debt_to_equity_is_percent,
            max_plausible_decimal_yield=self._config.data.max_plausible_decimal_yield,
            ratio_percent_threshold=self._config.data.ratio_percent_threshold,
        )
        snapshot = replace(snapshot, fetched_at=self._fetched_at())
        if snapshot.mapped_value_count < _MIN_FIELDS_TO_CACHE:
            logger.warning("Fundamental payload for %s was too thin to cache", ticker)
            return cached if cached is not None else snapshot

        with self._sessions() as session:
            cache.store_fundamental(session, snapshot, fetched_at=self._fetched_at())
            session.commit()
        return snapshot

    def _prices_are_fresh(
        self,
        coverage: tuple[date, date, datetime] | None,
        start: date,
        end: date,
    ) -> bool:
        if coverage is None:
            return False
        coverage_start, coverage_end, last_fetched_at = coverage
        if coverage_start > start or coverage_end < end or last_fetched_at is None:
            return False
        today = self._market_today()
        final_before = today - timedelta(days=self._config.data.history_is_final_after_days)
        if end <= final_before:
            return True
        age = self._fetched_at() - last_fetched_at
        return age <= timedelta(hours=self._config.data.price_ttl_hours)

    def _market_today(self) -> date:
        return market_today(self._now(), self._config.market.timezone)

    def _fetched_at(self) -> datetime:
        current = self._now()
        if current.tzinfo is None:
            return current
        return current.astimezone(timezone.utc).replace(tzinfo=None)

    def _call_with_retries(self, fn, what: str):
        attempts = self._config.data.fetch_retries
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                return fn()
            except Exception as exc:
                last = exc
                logger.warning("%s attempt %s/%s failed: %s", what, attempt, attempts, exc)
                if attempt < attempts and self._config.data.retry_sleep_seconds > 0:
                    time.sleep(self._config.data.retry_sleep_seconds)
        raise DataProviderError(f"{what} failed after {attempts} attempts") from last
