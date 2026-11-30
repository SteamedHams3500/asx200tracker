"""Application logging. Library imports stay quiet until the CLI configures this."""

from __future__ import annotations

import logging
from pathlib import Path


def configure_logging(level: str, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / "radar.log"
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    root = logging.getLogger()
    root.setLevel(level.upper())
    root.handlers.clear()

    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    root.addHandler(stream)

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
