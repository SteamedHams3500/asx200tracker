from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from radar.config import REQUIRED_DISCLAIMER, load_config
from radar.errors import ConfigError


def test_repository_config_loads(config):
    assert config.disclaimer == REQUIRED_DISCLAIMER
    assert config.market.index_ticker == "^AXJO"
    assert config.regimes["neutral"].score_threshold == 80
    assert config.regimes["risk_off"].max_alerts == 1
    assert config.bucket_for_score(74.9) == "70-75"
    assert config.bucket_for_score(75) == "75-80"
    assert config.bucket_for_score(80) == "80-85"
    assert config.bucket_for_score(100) == "85+"
    assert config.bucket_for_score(69.9) is None
    for regime in config.regimes.values():
        assert regime.weights.total == pytest.approx(1.0)


def test_paths_follow_the_config_file_not_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    loaded = load_config()
    assert loaded.project_root == Path(__file__).resolve().parents[1]
    assert loaded.universe.constituents_path.name == "asx200.csv"
    assert "radar.db" in loaded.database_url


def test_database_url_can_be_overridden(monkeypatch, tmp_path):
    monkeypatch.setenv("RADAR_DB_URL", "sqlite:///" + (tmp_path / "other.db").as_posix())
    loaded = load_config()
    assert loaded.database_url.endswith("other.db")


def test_secrets_in_yaml_are_rejected(tmp_path):
    source = Path(__file__).resolve().parents[1] / "config.yaml"
    text = source.read_text(encoding="utf-8") + "\nsmtp_password: hunter2\n"
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="Secrets"):
        load_config(path)


def test_weights_must_sum_to_one(tmp_path):
    source = (Path(__file__).resolve().parents[1] / "config.yaml").read_text(encoding="utf-8")
    broken = source.replace("trend: 0.20", "trend: 0.50", 1)
    path = tmp_path / "config.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(ConfigError, match="sum to"):
        load_config(path)


def test_last_completed_session_uses_sydney_close(config):
    # Monday 16:30 Sydney in November is AEDT (UTC+11), so 05:30 UTC.
    after_close = datetime(2026, 11, 30, 5, 30, tzinfo=timezone.utc)
    assert config.last_completed_session(after_close).isoformat() == "2026-11-30"
    before_close = datetime(2026, 11, 30, 4, 0, tzinfo=timezone.utc)
    assert config.last_completed_session(before_close).isoformat() == "2026-11-27"
