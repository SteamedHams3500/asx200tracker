from __future__ import annotations

from radar.__main__ import main


def test_check_command():
    assert main(["check"]) == 0


def test_init_db_command(monkeypatch, tmp_path):
    url = "sqlite:///" + (tmp_path / "cli.db").as_posix()
    monkeypatch.setenv("RADAR_DB_URL", url)
    assert main(["init-db"]) == 0
    assert (tmp_path / "cli.db").is_file()
