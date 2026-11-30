"""Build the live provider used by the CLI. Tests construct CachedDataProvider directly."""

from __future__ import annotations

from radar.config import AppConfig
from radar.data.provider import CachedDataProvider
from radar.data.yfinance_provider import YFinanceSource
from radar.db import build_engine, init_db, session_factory


def build_provider(config: AppConfig) -> CachedDataProvider:
    engine = build_engine(config.database_url)
    init_db(engine)
    return CachedDataProvider(session_factory(engine), YFinanceSource(), config, source_name="yfinance")
