"""Yahoo Finance source. Imported only when a live provider is built.

`history` is requested with auto_adjust=False so the cache keeps both the
traded close and the split-adjusted close. repair is left off: that path
imports scipy, which this project does not depend on. The end date passed to
Yahoo is exclusive, so the request uses the day after the last session we want.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from radar.errors import DataProviderError


class YFinanceSource:
    def fetch_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        import yfinance as yf

        try:
            history = yf.Ticker(ticker).history(
                start=start.isoformat(),
                end=(end + timedelta(days=1)).isoformat(),
                auto_adjust=False,
                actions=False,
                repair=False,
            )
        except Exception as exc:
            raise DataProviderError(f"yfinance price history failed for {ticker}: {exc}") from exc
        if history is None:
            return pd.DataFrame()
        return history

    def fetch_fundamentals_raw(self, ticker: str) -> dict:
        import yfinance as yf

        try:
            instrument = yf.Ticker(ticker)
            info = instrument.info or {}
            raw = dict(info)
        except Exception as exc:
            raise DataProviderError(f"yfinance info failed for {ticker}: {exc}") from exc
        raw["_calendar"] = _calendar_payload(instrument)
        return raw


def _calendar_payload(instrument: object) -> dict:
    """Best-effort earnings dates. Yahoo has changed this object's shape more than once."""
    try:
        calendar = instrument.calendar  # type: ignore[attr-defined]
    except Exception:
        return {}
    if isinstance(calendar, dict):
        return {str(key): _plain(value) for key, value in calendar.items()}
    if isinstance(calendar, pd.DataFrame) and not calendar.empty:
        payload: dict = {}
        if "Earnings Date" in calendar.index:
            payload["Earnings Date"] = [_plain(value) for value in calendar.loc["Earnings Date"].tolist()]
        elif "Earnings Date" in calendar.columns:
            payload["Earnings Date"] = [_plain(value) for value in calendar["Earnings Date"].tolist()]
        return payload
    return {}


def _plain(value: object) -> object:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
