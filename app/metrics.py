"""Calcul des variations mensuelles (mois N vs N-1) — fonctions pures sur DataFrame."""
from __future__ import annotations

import pandas as pd

from app.config import STABLE_THRESHOLD_PCT

KEYS = ["section", "metric", "country", "instrument", "category"]
# Métriques « point-dans-le-temps » pour lesquelles une comparaison mensuelle a un sens
EXCLUDED_METRICS = {"variation_mensuelle_publiee"}


def trend_of(pct: float | None, threshold: float = STABLE_THRESHOLD_PCT) -> str:
    if pct is None or pd.isna(pct):
        return "n/a"
    if pct > threshold:
        return "up"
    if pct < -threshold:
        return "down"
    return "flat"


TREND_ARROW = {"up": "↑", "down": "↓", "flat": "→", "n/a": "–"}


def compute_metrics(raw: pd.DataFrame) -> pd.DataFrame:
    """raw: colonnes period, section, metric, country, instrument, category, value, unit.

    Retourne une ligne par (série, période) pour laquelle le mois précédent existe :
    value, previous_value, abs_change (unité de la métrique), pct_change (relatif, en %), trend.
    """
    cols = KEYS + ["period", "value", "previous_value", "abs_change", "pct_change", "trend", "unit"]
    if raw.empty:
        return pd.DataFrame(columns=cols)
    df = raw[~raw["metric"].isin(EXCLUDED_METRICS)].copy()
    df["ts"] = pd.PeriodIndex(df["period"], freq="M")
    prev = df[KEYS + ["ts", "value"]].copy()
    prev["ts"] = prev["ts"] + 1
    prev = prev.rename(columns={"value": "previous_value"})
    out = df.merge(prev, on=KEYS + ["ts"], how="inner")
    out["abs_change"] = out["value"] - out["previous_value"]
    out["pct_change"] = out.apply(
        lambda r: (r["abs_change"] / abs(r["previous_value"]) * 100) if r["previous_value"] else None,
        axis=1)
    out["trend"] = out["pct_change"].map(trend_of)
    return out[cols].reset_index(drop=True)
