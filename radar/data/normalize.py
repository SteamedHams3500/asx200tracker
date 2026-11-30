"""Map a vendor info dict into a FundamentalSnapshot.

Scaling rules are arguments, not literals, because Yahoo has shipped the same
field as both a decimal and a percent. The chosen rule is recorded on
`scaled_fields` so a later review can see which numbers were rewritten.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from radar.data.types import FundamentalSnapshot


def normalize_fundamentals(
    ticker: str,
    raw: dict,
    *,
    as_of: date,
    available_at: date,
    source: str,
    tz_name: str,
    debt_to_equity_is_percent: bool,
    max_plausible_decimal_yield: float,
    ratio_percent_threshold: float,
) -> FundamentalSnapshot:
    scaled: list[str] = []
    price = _first_float(raw, "currentPrice", "regularMarketPrice", "previousClose")
    market_cap = _float(raw.get("marketCap"))
    free_cash_flow = _float(raw.get("freeCashflow"))
    fcf_yield = None
    if free_cash_flow is not None and market_cap not in (None, 0):
        fcf_yield = free_cash_flow / market_cap

    analyst_count = _int(raw.get("numberOfAnalystOpinions"))
    return FundamentalSnapshot(
        ticker=ticker,
        as_of=as_of,
        available_at=available_at,
        source=source,
        company_name=_text(raw.get("longName")) or _text(raw.get("shortName")),
        sector=_text(raw.get("sector")),
        currency=_text(raw.get("currency")) or _text(raw.get("financialCurrency")),
        price=price,
        market_cap=market_cap,
        roe=_ratio(raw.get("returnOnEquity"), "roe", ratio_percent_threshold, scaled),
        operating_margin=_ratio(raw.get("operatingMargins"), "operating_margin", ratio_percent_threshold, scaled),
        debt_to_equity=_debt(raw.get("debtToEquity"), debt_to_equity_is_percent),
        interest_cover=_float(raw.get("interestCoverage")),
        free_cash_flow=free_cash_flow,
        revenue_growth=_ratio(raw.get("revenueGrowth"), "revenue_growth", ratio_percent_threshold, scaled),
        eps_growth=_ratio(raw.get("earningsGrowth"), "eps_growth", ratio_percent_threshold, scaled),
        forward_pe=_float(raw.get("forwardPE")),
        trailing_pe=_float(raw.get("trailingPE")),
        peg=_float(raw.get("pegRatio")),
        fcf_yield=fcf_yield,
        dividend_yield=_dividend_yield(raw, price, max_plausible_decimal_yield, scaled),
        payout_ratio=_ratio(raw.get("payoutRatio"), "payout_ratio", ratio_percent_threshold, scaled),
        target_mean_price=_float(raw.get("targetMeanPrice")),
        analyst_count=analyst_count,
        next_earnings_date=_next_earnings_date(raw, as_of, tz_name),
        beta=_float(raw.get("beta")),
        scaled_fields=tuple(scaled),
        raw=raw,
    )


def _dividend_yield(raw: dict, price: float | None, max_plausible: float, scaled: list[str]) -> float | None:
    """Prefer cash dividend per share divided by price. That sidesteps Yahoo's yield unit changes."""
    rate = _float(raw.get("trailingAnnualDividendRate"))
    if rate is not None and price is not None and price > 0 and rate >= 0:
        return rate / price
    number = _float(raw.get("dividendYield"))
    if number is None or number < 0:
        return None
    if number > max_plausible:
        scaled.append("dividend_yield")
        return number / 100.0
    return number


def _next_earnings_date(raw: dict, as_of: date, tz_name: str) -> date | None:
    found: list[date] = []
    for key in ("earningsTimestamp", "earningsTimestampStart"):
        _collect_dates(raw.get(key), tz_name, found)
    calendar = raw.get("_calendar")
    if isinstance(calendar, dict):
        for key, value in calendar.items():
            if "earn" in str(key).lower():
                _collect_dates(value, tz_name, found)
    upcoming = [item for item in found if item >= as_of]
    if not upcoming:
        return None
    return min(upcoming)


def _collect_dates(value: object, tz_name: str, into: list[date]) -> None:
    if value is None:
        return
    if isinstance(value, datetime):
        into.append(value.date())
        return
    if isinstance(value, date):
        into.append(value)
        return
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value > 10_000_000:
            parsed = _from_unix(value, tz_name)
            if parsed is not None:
                into.append(parsed)
        return
    if isinstance(value, str):
        try:
            into.append(date.fromisoformat(value[:10]))
        except ValueError:
            return
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if "earn" in str(key).lower() or "date" in str(key).lower():
                _collect_dates(item, tz_name, into)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _collect_dates(item, tz_name, into)


def _from_unix(value: float, tz_name: str) -> date | None:
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).astimezone(ZoneInfo(tz_name)).date()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _ratio(value: object, field: str, threshold: float, scaled: list[str]) -> float | None:
    number = _float(value)
    if number is None:
        return None
    if abs(number) > threshold:
        scaled.append(field)
        return number / 100.0
    return number


def _debt(value: object, is_percent: bool) -> float | None:
    number = _float(value)
    if number is None:
        return None
    if is_percent:
        return number / 100.0
    return number


def _first_float(raw: dict, *keys: str) -> float | None:
    for key in keys:
        number = _float(raw.get(key))
        if number is not None:
            return number
    return None


def _float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _int(value: object) -> int | None:
    number = _float(value)
    if number is None:
        return None
    return int(number)


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
