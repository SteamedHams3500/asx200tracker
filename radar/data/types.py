"""Value objects returned by every data provider.

Confidence is derived from which core fields arrived. It is not a view on the
stock. Factor code can still neutral-score a single missing input even when the
snapshot as a whole is "full".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

# Fields a covered Yahoo quote can usually supply. Interest cover, PEG, and
# multi-year cash-flow consistency are often absent and are tracked separately
# so the snapshot flag is not "low" for every ASX name.
CORE_FIELDS: tuple[str, ...] = (
    "roe",
    "operating_margin",
    "debt_to_equity",
    "revenue_growth",
    "forward_pe",
    "dividend_yield",
    "target_mean_price",
)

TRACKED_FIELDS: tuple[str, ...] = CORE_FIELDS + (
    "interest_cover",
    "free_cash_flow",
    "eps_growth",
    "trailing_pe",
    "peg",
    "fcf_yield",
    "payout_ratio",
    "analyst_count",
    "next_earnings_date",
    "price",
)


def assess_confidence(present_core: int, core_total: int) -> str:
    if core_total <= 0:
        return "low"
    if present_core >= core_total:
        return "full"
    if present_core >= 3:
        return "partial"
    return "low"


@dataclass(frozen=True)
class FundamentalSnapshot:
    ticker: str
    as_of: date
    available_at: date | None
    source: str
    company_name: str | None = None
    sector: str | None = None
    currency: str | None = None
    price: float | None = None
    market_cap: float | None = None
    roe: float | None = None
    operating_margin: float | None = None
    debt_to_equity: float | None = None
    interest_cover: float | None = None
    free_cash_flow: float | None = None
    revenue_growth: float | None = None
    eps_growth: float | None = None
    forward_pe: float | None = None
    trailing_pe: float | None = None
    peg: float | None = None
    fcf_yield: float | None = None
    dividend_yield: float | None = None
    payout_ratio: float | None = None
    target_mean_price: float | None = None
    analyst_count: int | None = None
    next_earnings_date: date | None = None
    beta: float | None = None
    scaled_fields: tuple[str, ...] = ()
    raw: dict | None = None
    fetched_at: datetime | None = None

    @property
    def missing_fields(self) -> tuple[str, ...]:
        return tuple(name for name in TRACKED_FIELDS if getattr(self, name) is None)

    @property
    def data_confidence(self) -> str:
        present = sum(getattr(self, name) is not None for name in CORE_FIELDS)
        return assess_confidence(present, len(CORE_FIELDS))

    @property
    def low_data_confidence(self) -> bool:
        return self.data_confidence != "full"

    @property
    def mapped_value_count(self) -> int:
        return sum(getattr(self, name) is not None for name in TRACKED_FIELDS)


def empty_snapshot(ticker: str, as_of: date, source: str) -> FundamentalSnapshot:
    """Used when the only honest answer is 'we do not know this as of that date'."""
    return FundamentalSnapshot(ticker=ticker, as_of=as_of, available_at=None, source=source)
