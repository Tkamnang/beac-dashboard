import sys
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SAMPLE = ROOT / "data" / "samples" / "Statistiques-mensuelles-juin-2026.pdf"


@pytest.fixture(scope="session")
def parsed():
    from app.extraction.pdf_parser import parse_bulletin
    return parse_bulletin(SAMPLE)


@pytest.fixture(scope="session")
def raw(parsed):
    return pd.DataFrame([asdict(r) for r in parsed.records])


@pytest.fixture(scope="session")
def metrics(raw):
    from app.metrics import compute_metrics
    return compute_metrics(raw)
