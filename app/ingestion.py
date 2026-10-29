"""Ingestion : hash, détection de doublons, versioning, stockage, calcul des métriques."""
from __future__ import annotations

import hashlib
import logging
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import delete, select

from app import db
from app.config import ARCHIVE_DIR
from app.extraction.models import ParseError
from app.extraction.pdf_parser import parse_bulletin
from app.metrics import compute_metrics
from app.validation import Issue, validate

log = logging.getLogger(__name__)


def md5_of(path: str | Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class IngestResult:
    status: str  # "ingested" | "duplicate" | "rejected"
    message: str
    report_period: str | None = None
    version: int | None = None
    n_records: int = 0
    issues: list[Issue] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def is_known(path: str | Path) -> bool:
    """Ce fichier (même contenu) est-il déjà en base ?"""
    with db.session_scope() as s:
        return s.scalar(select(db.DataSource.id).where(db.DataSource.md5_hash == md5_of(path))) is not None


def ingest_pdf(path: str | Path, archive: bool = True, force: bool = False) -> IngestResult:
    """Ingère un PDF. Un fichier au hash déjà connu est ignoré (doublon).

    Si un autre fichier existe pour le même mois, une nouvelle version devient « courante »
    et les lignes de l'ancienne version sont conservées mais marquées non courantes.
    """
    path = Path(path)
    digest = md5_of(path)
    with db.session_scope() as s:
        existing = s.scalar(select(db.DataSource).where(db.DataSource.md5_hash == digest))
        if existing and not force:
            return IngestResult("duplicate", f"{path.name} déjà ingéré (hash identique).",
                                existing.report_period, existing.version)
        if existing and force:  # régénération explicitement confirmée : on remplace
            s.delete(existing)

    try:
        parsed = parse_bulletin(path)
    except ParseError as exc:
        return IngestResult("rejected", str(exc))
    issues = validate(parsed.records, parsed.report_period)
    errors = [i for i in issues if i.level == "error"]
    if errors:
        return IngestResult("rejected", "Validation en erreur : " + "; ".join(i.message for i in errors),
                            parsed.report_period, issues=issues, warnings=parsed.warnings)

    with db.session_scope() as s:
        last = s.scalar(select(db.DataSource.version).where(
            db.DataSource.report_period == parsed.report_period).order_by(db.DataSource.version.desc()))
        version = (last or 0) + 1
        if last:  # l'ancienne version n'est plus courante
            for old in s.scalars(select(db.DataSource).where(
                    db.DataSource.report_period == parsed.report_period)):
                old.is_current = False
            s.execute(db.RawData.__table__.update().where(
                db.RawData.source_id.in_(select(db.DataSource.id).where(
                    db.DataSource.report_period == parsed.report_period))).values(is_current=False))
        archived = ""
        if archive:
            dest = ARCHIVE_DIR / f"{parsed.report_period}_v{version}_{digest[:8]}.pdf"
            shutil.copy2(path, dest)
            archived = str(dest)
        notes = "\n".join(parsed.warnings + [f"[{i.level}] {i.message}" for i in issues])
        src = db.DataSource(
            filename=path.name, md5_hash=digest, bulletin_no=parsed.bulletin_no,
            report_period=parsed.report_period, version=version,
            status="warnings" if (issues or parsed.warnings) else "ok",
            n_records=len(parsed.records), notes=notes, archived_path=archived)
        s.add(src)
        s.flush()
        s.add_all(db.RawData(source_id=src.id, is_current=True, **{
            k: v for k, v in asdict(r).items()}) for r in parsed.records)
    recompute_metrics()
    log.info("Ingéré %s (période %s, v%d, %d valeurs)", path.name, parsed.report_period,
             version, len(parsed.records))
    return IngestResult("ingested", f"{path.name} ingéré.", parsed.report_period, version,
                        len(parsed.records), issues, parsed.warnings)


def load_raw() -> pd.DataFrame:
    """Toutes les lignes « courantes ». En cas de chevauchement entre bulletins, la valeur
    du bulletin le plus récent (période de rapport) l'emporte."""
    with db.session_scope() as s:
        rows = s.execute(
            select(db.RawData, db.DataSource.report_period)
            .join(db.DataSource, db.DataSource.id == db.RawData.source_id)
            .where(db.RawData.is_current.is_(True))).all()
        df = pd.DataFrame([{
            "period": r.period, "section": r.section, "metric": r.metric, "country": r.country,
            "instrument": r.instrument, "category": r.category, "value": r.value,
            "unit": r.unit, "note": r.note, "report_period": rp} for r, rp in rows])
    if df.empty:
        return df
    df = df.sort_values("report_period")
    keys = ["period", "section", "metric", "country", "instrument", "category"]
    return df.drop_duplicates(keys, keep="last").drop(columns="report_period").reset_index(drop=True)


def recompute_metrics() -> int:
    raw = load_raw()
    metrics = compute_metrics(raw) if not raw.empty else pd.DataFrame()
    with db.session_scope() as s:
        s.execute(delete(db.ComputedMetric))
        if not metrics.empty:
            m = metrics.astype(object).where(metrics.notna(), None)
            s.add_all(db.ComputedMetric(**row) for row in m.to_dict("records"))
    return len(metrics)


def load_metrics() -> pd.DataFrame:
    with db.session_scope() as s:
        rows = s.scalars(select(db.ComputedMetric)).all()
        return pd.DataFrame([{c.name: getattr(r, c.name) for c in db.ComputedMetric.__table__.columns}
                             for r in rows])


def list_sources() -> pd.DataFrame:
    with db.session_scope() as s:
        rows = s.scalars(select(db.DataSource).order_by(db.DataSource.ingested_at.desc())).all()
        return pd.DataFrame([{
            "id": r.id, "fichier": r.filename, "période": r.report_period, "bulletin": r.bulletin_no,
            "version": r.version, "courante": r.is_current, "statut": r.status,
            "valeurs": r.n_records, "ingéré le": r.ingested_at.strftime("%Y-%m-%d %H:%M"),
            "md5": r.md5_hash} for r in rows])
