from __future__ import annotations

from datetime import date, datetime, timezone

from radar.data.normalize import normalize_fundamentals
from radar.data.prices import standardize_prices


def _snapshot(raw: dict):
    return normalize_fundamentals(
        "BHP.AX",
        raw,
        as_of=date(2026, 11, 30),
        available_at=date(2026, 11, 30),
        source="fake",
        tz_name="Australia/Sydney",
        debt_to_equity_is_percent=True,
        max_plausible_decimal_yield=0.25,
        ratio_percent_threshold=2.0,
    )


def test_cash_dividend_and_percent_debt_are_normalised():
    snapshot = _snapshot(
        {
            "longName": "BHP Group",
            "currentPrice": 40.0,
            "trailingAnnualDividendRate": 2.0,
            "debtToEquity": 55.0,
            "returnOnEquity": 0.18,
            "operatingMargins": 0.30,
            "revenueGrowth": 0.05,
            "forwardPE": 11.0,
            "targetMeanPrice": 48.0,
            "freeCashflow": 1_000.0,
            "marketCap": 20_000.0,
        }
    )
    assert snapshot.dividend_yield == 0.05
    assert snapshot.debt_to_equity == 0.55
    assert snapshot.fcf_yield == 0.05
    assert snapshot.roe == 0.18
    assert "dividend_yield" not in snapshot.scaled_fields
    assert snapshot.data_confidence == "full"
    assert snapshot.low_data_confidence is False


def test_legacy_percent_fields_are_scaled_and_flagged():
    snapshot = _snapshot(
        {
            "currentPrice": 10.0,
            "dividendYield": 4.5,
            "returnOnEquity": 18.0,
            "operatingMargins": 30.0,
        }
    )
    assert snapshot.dividend_yield == 0.045
    assert snapshot.roe == 0.18
    assert snapshot.operating_margin == 0.30
    assert "dividend_yield" in snapshot.scaled_fields
    assert "roe" in snapshot.scaled_fields


def test_past_earnings_are_not_treated_as_upcoming():
    past = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()
    future = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc).timestamp()
    snapshot = _snapshot(
        {
            "earningsTimestamp": past,
            "_calendar": {"Earnings Date": [future], "Ex-Dividend Date": ["2026-12-01"]},
        }
    )
    assert snapshot.next_earnings_date == date(2026, 12, 10)


def test_missing_payload_is_low_confidence_and_does_not_crash():
    snapshot = _snapshot({})
    assert snapshot.data_confidence == "low"
    assert snapshot.roe is None
    assert "forward_pe" in snapshot.missing_fields


def test_sydney_timestamp_keeps_the_session_date():
    import pandas as pd

    index = pd.DatetimeIndex([pd.Timestamp("2024-06-03", tz="Australia/Sydney")])
    raw = pd.DataFrame(
        {"Open": [1], "High": [2], "Low": [0.5], "Close": [1.5], "Adj Close": [1.4], "Volume": [10]},
        index=index,
    )
    frame = standardize_prices(raw, "Australia/Sydney")
    assert list(frame.index) == [date(2024, 6, 3)]
    assert frame.iloc[0]["adj_close"] == 1.4
