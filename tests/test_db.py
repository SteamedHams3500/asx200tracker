from __future__ import annotations

from radar.db import build_engine, init_db, table_names


def test_init_db_creates_the_schema(tmp_path):
    url = "sqlite:///" + (tmp_path / "nested" / "radar.db").as_posix()
    engine = build_engine(url)
    init_db(engine)
    names = table_names(engine)
    assert {
        "constituents",
        "price_bars",
        "price_sync",
        "fundamental_snapshots",
        "regimes",
        "scores",
        "signals",
        "signal_marks",
        "alert_log",
        "backtest_runs",
        "backtest_observations",
        "bucket_stats",
    } <= names
