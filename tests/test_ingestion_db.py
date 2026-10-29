"""Tests de bout en bout (nécessitent SQLAlchemy)."""
import pytest

pytest.importorskip("sqlalchemy")

from app import db, ingestion  # noqa: E402
from app.startup import check_state  # noqa: E402
from tests.conftest import SAMPLE  # noqa: E402


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(ingestion, "ARCHIVE_DIR", tmp_path)
    db.init_db(f"sqlite:///{tmp_path / 't.db'}")
    yield tmp_path


def test_ingest_then_duplicate_then_force(fresh_db):
    r1 = ingestion.ingest_pdf(SAMPLE)
    assert r1.status == "ingested" and r1.version == 1 and r1.n_records > 500
    assert ingestion.ingest_pdf(SAMPLE).status == "duplicate"
    r3 = ingestion.ingest_pdf(SAMPLE, force=True)
    assert r3.status == "ingested"
    assert len(ingestion.list_sources()) == 1  # remplacée, pas dupliquée


def test_metrics_populated(fresh_db):
    ingestion.ingest_pdf(SAMPLE)
    m = ingestion.load_metrics()
    assert not m.empty and "pct_change" in m.columns
    assert not ingestion.load_raw().empty


def test_state_detection(fresh_db, tmp_path):
    up = tmp_path / "up"; up.mkdir()
    assert check_state(up).kind == "empty"
    (up / "a.pdf").write_bytes(SAMPLE.read_bytes())
    assert check_state(up).kind == "new_files"
    ingestion.ingest_pdf(up / "a.pdf")
    assert check_state(up).kind == "up_to_date"


def test_garbage_pdf_rejected(fresh_db, tmp_path):
    from reportlab.pdfgen import canvas
    p = tmp_path / "bad.pdf"; c = canvas.Canvas(str(p)); c.drawString(50, 700, "hello"); c.save()
    assert ingestion.ingest_pdf(p).status == "rejected"
