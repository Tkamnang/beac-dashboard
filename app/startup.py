"""Phase 2 : détection de l'état des données au lancement."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func, select

from app import db
from app.config import UPLOAD_DIR
from app.ingestion import md5_of


@dataclass
class StartupState:
    kind: str  # "empty" | "up_to_date" | "new_files"
    n_sources: int = 0
    latest_period: str | None = None
    new_files: list[Path] = field(default_factory=list)
    known_files: list[Path] = field(default_factory=list)


def check_state(upload_dir: Path = UPLOAD_DIR) -> StartupState:
    with db.session_scope() as s:
        n = s.scalar(select(func.count(db.DataSource.id))) or 0
        latest = s.scalar(select(func.max(db.DataSource.report_period)))
        hashes = set(s.scalars(select(db.DataSource.md5_hash)))
    pdfs = sorted(Path(upload_dir).glob("*.pdf"))
    new = [p for p in pdfs if md5_of(p) not in hashes]
    known = [p for p in pdfs if p not in new]
    if n == 0 and not new:
        return StartupState("empty", 0, None, [], known)
    return StartupState("new_files" if new else "up_to_date", n, latest, new, known)
