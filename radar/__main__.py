"""Command line.

Step 1 commands:
  python -m radar check
  python -m radar init-db
  python -m radar fetch BHP.AX --start 2024-01-01

The daily `run` command arrives with the scheduler stage. Windows Task
Scheduler should start in this project directory.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta, timezone

from radar import __version__
from radar.config import load_config
from radar.db import build_engine, init_db
from radar.errors import RadarError
from radar.logging_config import configure_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="radar", description="ASX200 Radar")
    parser.add_argument("--version", action="version", version=f"ASX200 Radar {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="Show the resolved configuration and the latest completed session")
    sub.add_parser("init-db", help="Create the SQLite database if it does not exist")

    fetch = sub.add_parser("fetch", help="Download one ticker into the local cache")
    fetch.add_argument("ticker", help="Yahoo ticker, for example BHP.AX or ^AXJO")
    fetch.add_argument("--start", help="First session date YYYY-MM-DD. Default: one year before the last close")

    args = parser.parse_args(argv)
    try:
        config = load_config()
        configure_logging(config.logging.level, config.logging.directory)
        if args.command == "check":
            return _check(config)
        if args.command == "init-db":
            return _init_db(config)
        if args.command == "fetch":
            return _fetch(config, args.ticker, args.start)
    except RadarError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


def _check(config) -> int:
    now = datetime.now(timezone.utc)
    session = config.last_completed_session(now)
    print(f"ASX200 Radar {__version__}")
    print(f"config: {config.config_path}")
    print(f"database: {config.database_url}")
    print(f"timezone: {config.market.timezone}")
    print(f"last completed session: {session.isoformat()}")
    print(f"index: {config.market.index_ticker}")
    for name, regime in config.regimes.items():
        print(
            f"regime {name}: threshold {regime.score_threshold:.0f}, "
            f"max alerts {regime.max_alerts}, weights sum {regime.weights.total:.2f}"
        )
    print(f"email: {'configured' if config.smtp.enabled else 'off'}")
    print(f"telegram: {'configured' if config.telegram.enabled else 'off'}")
    print(config.disclaimer)
    return 0


def _init_db(config) -> int:
    engine = build_engine(config.database_url)
    init_db(engine)
    print(f"database ready: {config.database_url}")
    return 0


def _fetch(config, ticker: str, start_text: str | None) -> int:
    from radar.data.factory import build_provider

    now = datetime.now(timezone.utc)
    end = config.last_completed_session(now)
    start = date.fromisoformat(start_text) if start_text else end - timedelta(days=365)
    provider = build_provider(config)
    prices = provider.get_prices(ticker, start, end)
    fundamentals = provider.get_fundamentals(ticker, end)
    if prices.empty:
        print(f"error: no prices stored for {ticker}", file=sys.stderr)
        return 1
    last = prices.iloc[-1]
    print(f"{ticker}")
    print(f"prices: {len(prices)} bars  {prices.index[0]} -> {prices.index[-1]}")
    print(f"last close {last['close']:.4f}  adjusted {last['adj_close']:.4f}")
    print(
        f"fundamentals as of {fundamentals.as_of} "
        f"(available {fundamentals.available_at}, confidence {fundamentals.data_confidence})"
    )
    for name in (
        "company_name",
        "sector",
        "roe",
        "operating_margin",
        "debt_to_equity",
        "revenue_growth",
        "forward_pe",
        "dividend_yield",
        "target_mean_price",
        "analyst_count",
        "next_earnings_date",
    ):
        value = getattr(fundamentals, name)
        if value is not None:
            print(f"  {name}: {value}")
    if fundamentals.missing_fields:
        print("  missing: " + ", ".join(fundamentals.missing_fields))
    if fundamentals.scaled_fields:
        print("  rescaled from percent: " + ", ".join(fundamentals.scaled_fields))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
