"""Turn vendor price frames into one column layout and a session-date index."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from radar.errors import DataProviderError

PRICE_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "adj_close", "volume")

_COLUMN_ALIASES = {
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "adj close": "adj_close",
    "adj_close": "adj_close",
    "volume": "volume",
}


def empty_price_frame() -> pd.DataFrame:
    frame = pd.DataFrame(columns=list(PRICE_COLUMNS))
    frame.index = pd.Index([], name="date")
    return frame


def standardize_prices(frame: pd.DataFrame, tz_name: str) -> pd.DataFrame:
    """Accept a Yahoo-style frame or an already standard frame.

    Session dates are taken in the market timezone. A UTC conversion would
    move some ASX bars onto the previous calendar day.
    """
    if frame is None or frame.empty:
        return empty_price_frame()
    if isinstance(frame.columns, pd.MultiIndex):
        raise DataProviderError("Price frame has multi-level columns; download one ticker at a time")

    renamed = frame.copy()
    renamed.columns = [_COLUMN_ALIASES.get(str(column).strip().lower(), str(column).strip().lower()) for column in renamed.columns]
    if "close" not in renamed.columns:
        raise DataProviderError("Price frame is missing a close column")
    if "adj_close" not in renamed.columns:
        renamed["adj_close"] = renamed["close"]
    for column in ("open", "high", "low", "volume"):
        if column not in renamed.columns:
            renamed[column] = pd.NA

    dates = [_session_date(value, tz_name) for value in renamed.index]
    out = renamed.loc[:, list(PRICE_COLUMNS)].copy()
    out.index = pd.Index(dates, name="date")
    out = out[~out.index.duplicated(keep="last")]
    out = out[pd.to_numeric(out["close"], errors="coerce").notna()]
    out = out.sort_index()
    for column in PRICE_COLUMNS:
        out[column] = pd.to_numeric(out[column], errors="coerce")
    return out


def _session_date(value: object, tz_name: str) -> date:
    if isinstance(value, datetime):
        stamp = pd.Timestamp(value)
    elif isinstance(value, date):
        return value
    else:
        stamp = pd.Timestamp(value)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert(tz_name)
    return stamp.date()
