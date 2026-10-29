"""Configuration centrale (surchargeable par variables d'environnement)."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("BEAC_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = Path(os.getenv("BEAC_UPLOAD_DIR", DATA_DIR / "uploads"))
ARCHIVE_DIR = Path(os.getenv("BEAC_ARCHIVE_DIR", DATA_DIR / "archive"))
EXPORT_DIR = Path(os.getenv("BEAC_EXPORT_DIR", DATA_DIR / "exports"))
LOG_DIR = Path(os.getenv("BEAC_LOG_DIR", BASE_DIR / "logs"))
DATABASE_URL = os.getenv("BEAC_DATABASE_URL", f"sqlite:///{DATA_DIR / 'beac.db'}")

HOST = os.getenv("BEAC_HOST", "127.0.0.1")
PORT = int(os.getenv("BEAC_PORT", "8050"))

# Pays de la CEMAC : libellé PDF (majuscules, sans accents) -> (ISO3, libellé canonique)
COUNTRIES = {
    "CAMEROUN": ("CMR", "Cameroun"),
    "RCA": ("CAF", "République Centrafricaine"),
    "REPUBLIQUE CENTRAFRICAINE": ("CAF", "République Centrafricaine"),
    "CONGO": ("COG", "Congo"),
    "GABON": ("GAB", "Gabon"),
    "GUINEE EQUATORIALE": ("GNQ", "Guinée Equatoriale"),
    "TCHAD": ("TCD", "Tchad"),
}
CANONICAL_COUNTRIES = ["Cameroun", "République Centrafricaine", "Congo",
                       "Gabon", "Guinée Equatoriale", "Tchad"]
ISO3 = {c[1]: c[0] for c in COUNTRIES.values()}

# Seuil (en % de variation) en dessous duquel une évolution est jugée « stable »
STABLE_THRESHOLD_PCT = float(os.getenv("BEAC_STABLE_THRESHOLD", "0.05"))

# Palette UI
COLOR_UP = "#10B981"
COLOR_DOWN = "#EF4444"
COLOR_FLAT = "#9CA3AF"
COLOR_NAVY = "#0B2447"
COLOR_SLATE = "#475569"

for _d in (UPLOAD_DIR, ARCHIVE_DIR, EXPORT_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)
