from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from radar.config import load_config
from radar.db import build_engine, init_db, session_factory


@pytest.fixture
def config():
    return load_config()


@pytest.fixture
def sessions(tmp_path, config):
    url = "sqlite:///" + (tmp_path / "test.db").as_posix()
    engine = build_engine(url)
    init_db(engine)
    return session_factory(engine)


def make_prices(start: date, rows: int, *, close: float = 10.0) -> pd.DataFrame:
    dates = [start + timedelta(days=offset) for offset in range(rows)]
    return pd.DataFrame(
        {
            "open": [close] * rows,
            "high": [close + 1] * rows,
            "low": [close - 1] * rows,
            "close": [close] * rows,
            "adj_close": [close] * rows,
            "volume": [1_000_000.0] * rows,
        },
        index=pd.Index(dates, name="date"),
    )
