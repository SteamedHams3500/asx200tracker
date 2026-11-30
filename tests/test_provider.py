from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from radar.data.provider import CachedDataProvider
from radar.errors import DataProviderError
from tests.conftest import make_prices

RICH_INFO = {
    "longName": "BHP Group",
    "sector": "Basic Materials",
    "currency": "AUD",
    "currentPrice": 40.0,
    "marketCap": 200_000_000_000,
    "returnOnEquity": 0.20,
    "operatingMargins": 0.30,
    "debtToEquity": 50.0,
    "revenueGrowth": 0.08,
    "earningsGrowth": 0.10,
    "forwardPE": 12.0,
    "trailingPE": 13.0,
    "trailingAnnualDividendRate": 2.0,
    "payoutRatio": 0.6,
    "targetMeanPrice": 50.0,
    "numberOfAnalystOpinions": 12,
    "freeCashflow": 8_000_000_000,
}


class FakeSource:
    def __init__(self) -> None:
        self.price_calls = 0
        self.fund_calls = 0
        self.fail_prices = 0
        self.frames: dict = {}
        self.info: dict = {}

    def fetch_prices(self, ticker: str, start: date, end: date):
        self.price_calls += 1
        if self.fail_prices:
            self.fail_prices -= 1
            raise RuntimeError("network down")
        return self.frames[ticker]

    def fetch_fundamentals_raw(self, ticker: str) -> dict:
        self.fund_calls += 1
        if ticker not in self.info:
            raise RuntimeError("no info")
        return self.info[ticker]


def _provider(sessions, config, source: FakeSource, moments: list[datetime]) -> CachedDataProvider:
    config = replace(config, data=replace(config.data, retry_sleep_seconds=0))
    clock = {"index": 0}

    def now() -> datetime:
        return moments[min(clock["index"], len(moments) - 1)]

    provider = CachedDataProvider(
        sessions,
        source,
        config,
        source_name="fake",
        now=now,
    )
    provider._clock = clock  # type: ignore[attr-defined]
    return provider


def _advance(provider: CachedDataProvider) -> None:
    provider._clock["index"] += 1  # type: ignore[attr-defined]


def test_prices_are_cached_and_a_finished_history_is_not_refetched(sessions, config):
    source = FakeSource()
    start = date(2020, 1, 2)
    source.frames["BHP.AX"] = make_prices(start, 5, close=20)
    # Well after the sample window, so the window is "finished" history.
    moment = datetime(2024, 6, 3, 6, 0, tzinfo=timezone.utc)
    provider = _provider(sessions, config, source, [moment])

    first = provider.get_prices("BHP.AX", start, date(2020, 1, 6))
    second = provider.get_prices("BHP.AX", start, date(2020, 1, 6))

    assert source.price_calls == 1
    assert len(first) == 5
    assert list(second["close"]) == [20, 20, 20, 20, 20]


def test_recent_prices_refetch_after_the_ttl(sessions, config):
    source = FakeSource()
    start = date(2026, 11, 20)
    source.frames["BHP.AX"] = make_prices(start, 6, close=21)
    first_moment = datetime(2026, 11, 27, 6, 0, tzinfo=timezone.utc)
    later = first_moment + timedelta(hours=config.data.price_ttl_hours + 1)
    provider = _provider(sessions, config, source, [first_moment, later])

    provider.get_prices("BHP.AX", start, date(2026, 11, 25))
    _advance(provider)
    provider.get_prices("BHP.AX", start, date(2026, 11, 25))
    assert source.price_calls == 2


def test_failed_fetch_falls_back_to_cache(sessions, config):
    source = FakeSource()
    start = date(2026, 11, 24)
    # End stays inside the "recent" window even after the clock moves past the TTL,
    # so the second call must hit the network and then fall back to the cache.
    source.frames["BHP.AX"] = make_prices(start, 3, close=22)
    moment = datetime(2026, 11, 27, 6, 0, tzinfo=timezone.utc)
    later = moment + timedelta(hours=config.data.price_ttl_hours + 1)
    provider = _provider(sessions, config, source, [moment, later])
    provider.get_prices("BHP.AX", start, date(2026, 11, 26))

    source.fail_prices = 5
    _advance(provider)
    cached = provider.get_prices("BHP.AX", start, date(2026, 11, 26))
    assert len(cached) == 3
    assert source.price_calls > 1


def test_past_fundamentals_do_not_call_the_vendor(sessions, config):
    source = FakeSource()
    source.info["BHP.AX"] = dict(RICH_INFO)
    moment = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
    provider = _provider(sessions, config, source, [moment])

    past = provider.get_fundamentals("BHP.AX", date(2021, 6, 30))

    assert source.fund_calls == 0
    assert past.roe is None
    assert past.data_confidence == "low"
    assert past.available_at is None


def test_live_fundamentals_are_cached_and_hidden_from_earlier_dates(sessions, config):
    source = FakeSource()
    source.info["BHP.AX"] = dict(RICH_INFO)
    moment = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
    provider = _provider(sessions, config, source, [moment])

    live = provider.get_fundamentals("BHP.AX", date(2026, 11, 30))
    again = provider.get_fundamentals("BHP.AX", date(2026, 11, 30))
    earlier = provider.get_fundamentals("BHP.AX", date(2026, 11, 29))

    assert source.fund_calls == 1
    assert live.debt_to_equity == pytest.approx(0.50)
    assert live.dividend_yield == pytest.approx(0.05)
    assert live.data_confidence == "full"
    assert again.roe == live.roe
    assert earlier.roe is None
    assert earlier.available_at is None


def test_thin_payload_is_not_cached(sessions, config):
    source = FakeSource()
    source.info["ZZZ.AX"] = {"longName": "Empty"}
    moment = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
    later = moment + timedelta(hours=1)
    provider = _provider(sessions, config, source, [moment, later])

    first = provider.get_fundamentals("ZZZ.AX", date(2026, 11, 30))
    _advance(provider)
    provider.get_fundamentals("ZZZ.AX", date(2026, 11, 30))

    assert first.data_confidence == "low"
    assert source.fund_calls == 2


def test_fundamentals_refetch_after_the_ttl(sessions, config):
    source = FakeSource()
    source.info["BHP.AX"] = dict(RICH_INFO)
    moment = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
    later = moment + timedelta(hours=config.data.fundamentals_ttl_hours + 1)
    provider = _provider(sessions, config, source, [moment, later])

    provider.get_fundamentals("BHP.AX", provider._market_today())
    _advance(provider)
    refreshed = provider.get_fundamentals("BHP.AX", provider._market_today())

    assert source.fund_calls == 2
    assert refreshed.available_at == date(2026, 12, 1)


def test_retries_then_raises_when_nothing_is_cached(sessions, config):
    source = FakeSource()
    moment = datetime(2026, 11, 27, 6, 0, tzinfo=timezone.utc)
    provider = _provider(sessions, config, source, [moment])
    source.fail_prices = 5
    with pytest.raises(DataProviderError):
        provider.get_prices("BHP.AX", date(2026, 11, 20), date(2026, 11, 25))
    assert source.price_calls == config.data.fetch_retries
