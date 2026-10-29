"""Journalisation : console + fichier tournant (traçabilité des ingestions)."""
import logging
from logging.handlers import RotatingFileHandler

from app.config import LOG_DIR


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if root.handlers:
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s — %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file = RotatingFileHandler(LOG_DIR / "beac.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    file.setFormatter(fmt)
    root.setLevel(level)
    root.addHandler(console)
    root.addHandler(file)
