"""Modèle de données (SQLAlchemy 2.0) : Data_Sources, Raw_Data, Computed_Metrics."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import (Boolean, DateTime, Float, ForeignKey, Index, Integer, String,
                        Text, create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from app.config import DATABASE_URL


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    md5_hash: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    bulletin_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    report_period: Mapped[str] = mapped_column(String(7), index=True)  # AAAA-MM
    version: Mapped[int] = mapped_column(Integer, default=1)  # version pour ce mois
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | warnings | error
    n_records: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    archived_path: Mapped[str] = mapped_column(String(500), default="")
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    raw_rows: Mapped[list["RawData"]] = relationship(back_populates="source",
                                                     cascade="all, delete-orphan")


class RawData(Base):
    __tablename__ = "raw_data"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), index=True)
    period: Mapped[str] = mapped_column(String(7), index=True)
    section: Mapped[str] = mapped_column(String(40))
    metric: Mapped[str] = mapped_column(String(60), index=True)
    country: Mapped[str] = mapped_column(String(40), default="CEMAC")
    instrument: Mapped[str] = mapped_column(String(8), default="ALL")
    category: Mapped[str] = mapped_column(String(80), default="")
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20), default="")
    note: Mapped[str] = mapped_column(String(120), default="")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    source: Mapped[DataSource] = relationship(back_populates="raw_rows")
    __table_args__ = (Index("ix_raw_series", "metric", "country", "instrument", "category"),)


class ComputedMetric(Base):
    __tablename__ = "computed_metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    period: Mapped[str] = mapped_column(String(7), index=True)
    section: Mapped[str] = mapped_column(String(40))
    metric: Mapped[str] = mapped_column(String(60), index=True)
    country: Mapped[str] = mapped_column(String(40), default="CEMAC")
    instrument: Mapped[str] = mapped_column(String(8), default="ALL")
    category: Mapped[str] = mapped_column(String(80), default="")
    unit: Mapped[str] = mapped_column(String(20), default="")
    value: Mapped[float] = mapped_column(Float)
    previous_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    abs_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    pct_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    trend: Mapped[str] = mapped_column(String(5), default="n/a")


_engine = None
_Session = None


def get_engine(url: str | None = None):
    global _engine, _Session
    if url is not None or _engine is None:
        _engine = create_engine(url or DATABASE_URL, future=True)
        _Session = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def init_db(url: str | None = None):
    engine = get_engine(url)
    Base.metadata.create_all(engine)
    return engine


@contextmanager
def session_scope():
    get_engine()
    s = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
