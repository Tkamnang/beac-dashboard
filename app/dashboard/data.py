"""Préparation des données d'affichage (pandas pur, sans dépendance UI) — partagée
entre le dashboard web et l'export PDF."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from app.config import CANONICAL_COUNTRIES
from app.extraction.pdf_parser import previous_period

MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
             "septembre", "octobre", "novembre", "décembre"]


def period_label(p: str) -> str:
    return f"{MONTHS_FR[int(p[5:7]) - 1]} {p[:4]}"


def fmt(x: float | None, decimals: int = 1, signed: bool = False) -> str:
    """Format français : 10 219,3 (espace insécable fine en séparateur de milliers)."""
    if x is None or pd.isna(x):
        return "—"
    s = f"{x:{'+' if signed else ''},.{decimals}f}"
    return s.replace(",", "\u202f").replace(".", ",")


@dataclass
class Kpi:
    label: str
    value: float | None
    unit: str
    decimals: int
    pct_change: float | None
    abs_change: float | None
    trend: str
    is_rate: bool  # True : la variation absolue est en points de %

    @property
    def value_text(self) -> str:
        return f"{fmt(self.value, self.decimals)} {self.unit}".strip()

    @property
    def pct_text(self) -> str:
        return "n/d" if self.pct_change is None or pd.isna(self.pct_change) \
            else f"{fmt(self.pct_change, 2, True)} %"

    @property
    def abs_text(self) -> str:
        if self.abs_change is None or pd.isna(self.abs_change):
            return ""
        return f"{fmt(self.abs_change, 2, True)} {'pt' if self.is_rate else self.unit}".strip()


# (libellé, métrique, instrument, catégorie, diviseur, unité, décimales, est_taux)
KPI_DEFS = [
    ("Encours des valeurs du Trésor", "encours", "ALL", "", 1000, "Md FCFA", 1, False),
    ("Coût moyen des ressources", "cout_ressources", "ALL", "", 1, "%", 2, True),
    ("Coût moyen BTA", "cout_ressources", "BTA", "", 1, "%", 2, True),
    ("Coût moyen OTA", "cout_ressources", "OTA", "", 1, "%", 2, True),
    ("Taux de souscription", "taux_souscription", "ALL", "", 1, "%", 2, True),
    ("Participation des SVT", "taux_participation_svt", "ALL", "", 1, "%", 2, True),
    ("Achat-ventes (cumul nominal)", "echanges_valeur_nominale", "ALL", "Achat-ventes de titres", 1, "Md FCFA", 1, False),
    ("Pension livrée (cumul nominal)", "echanges_valeur_nominale", "ALL", "Pension-livrées interbancaires", 1, "Md FCFA", 1, False),
    ("Encours / PIB", "taux_endettement_pib", "ALL", "", 1, "%", 1, True),
]


def _lookup(df: pd.DataFrame, period: str, metric: str, country="CEMAC", instrument="ALL", category=""):
    if df.empty:
        return df
    return df[(df.period == period) & (df.metric == metric) & (df.country == country)
              & (df.instrument == instrument) & (df.category == category)]


def build_kpis(raw: pd.DataFrame, metrics: pd.DataFrame, period: str) -> list[Kpi]:
    out: list[Kpi] = []
    for label, metric, inst, cat, div, unit, dec, is_rate in KPI_DEFS:
        r = _lookup(raw, period, metric, "CEMAC", inst, cat)
        if r.empty and metric == "taux_endettement_pib":  # valeur annuelle la plus récente ≤ période
            sub = raw[(raw.metric == metric) & (raw.period <= period)].sort_values("period")
            r = sub.tail(1)
        if r.empty:
            continue
        m = _lookup(metrics, period, metric, "CEMAC", inst, cat) if not metrics.empty else metrics
        pct = ab = None
        trend = "n/a"
        if not m.empty:
            pct, ab, trend = m.iloc[0]["pct_change"], m.iloc[0]["abs_change"], m.iloc[0]["trend"]
            ab = ab / div if ab is not None and not pd.isna(ab) else None
        out.append(Kpi(label, r.iloc[0]["value"] / div, unit, dec, pct, ab, trend, is_rate))
    return out


def time_series(raw: pd.DataFrame, metric: str, country="CEMAC", instrument="ALL",
                category="", divisor: float = 1.0, last_n_months: int | None = 12,
                until: str | None = None) -> pd.DataFrame:
    """Série (period, value). Si last_n_months est fixé, fenêtre glissante se terminant à `until`."""
    s = raw[(raw.metric == metric) & (raw.country == country) & (raw.instrument == instrument)
            & (raw.category == category)].copy()
    if until:
        s = s[s.period <= until]
    s = s.sort_values("period")
    if last_n_months:
        start = pd.Period(until or s.period.max(), "M") - (last_n_months - 1) if not s.empty else None
        if start is not None:
            s = s[s.period >= str(start)]
    s["value"] = s["value"] / divisor
    return s[["period", "value"]].reset_index(drop=True)


def country_snapshot(raw: pd.DataFrame, metrics: pd.DataFrame, period: str) -> pd.DataFrame:
    """Encours par pays pour `period` avec variation mensuelle."""
    rows = []
    for c in CANONICAL_COUNTRIES:
        r = _lookup(raw, period, "encours", c)
        if r.empty:
            continue
        prev = _lookup(raw, previous_period(period), "encours", c)
        v = r.iloc[0]["value"] / 1000
        pv = prev.iloc[0]["value"] / 1000 if not prev.empty else None
        rows.append({"Pays": c, "Encours (Md FCFA)": v,
                     "Mois précédent (Md FCFA)": pv,
                     "Variation (%)": (v / pv - 1) * 100 if pv else None})
    return pd.DataFrame(rows)


def instrument_table(raw: pd.DataFrame, period: str, metric: str) -> pd.DataFrame:
    """Tableau pays × (BTA, OTA) pour une métrique de taux, à `period` et au mois précédent."""
    rows = []
    prev = previous_period(period)
    for c in ["CEMAC"] + CANONICAL_COUNTRIES:
        row = {"Pays": "CEMAC (moy.)" if c == "CEMAC" else c}
        for inst in ("BTA", "OTA"):
            for per, tag in ((prev, "N-1"), (period, "N")):
                r = _lookup(raw, per, metric, c, inst)
                row[f"{inst} {tag}"] = r.iloc[0]["value"] if not r.empty else None
        rows.append(row)
    return pd.DataFrame(rows)


def holders(raw: pd.DataFrame, period: str, country: str = "CEMAC") -> pd.DataFrame:
    section = "detenteurs" if country == "CEMAC" else "detenteurs_pays"
    d = raw[(raw.section == section) & (raw.metric == "detention_montant") & (raw.country == country)
            & (raw.instrument == "ALL") & (raw.category != "Total") & (raw.period == period)]
    return d[["category", "value"]].rename(columns={"category": "Détenteur", "value": "Md FCFA"})


def maturity(raw: pd.DataFrame, period: str) -> pd.DataFrame:
    d = raw[(raw.metric == "structure_maturite_volume") & (raw.category != "Total")
            & (raw.period == period)]
    return d[["category", "value"]].rename(columns={"category": "Maturité résiduelle", "value": "M FCFA"})


def auto_summary(kpis: list[Kpi], period: str) -> str:
    """Phrase de synthèse générée à partir des KPIs (utilisée dans le PDF)."""
    by = {k.label: k for k in kpis}
    parts = []
    e = by.get("Encours des valeurs du Trésor")
    if e:
        parts.append(f"L'encours atteint {e.value_text} fin {period_label(period)} ({e.pct_text} sur un mois).")
    c = by.get("Coût moyen des ressources")
    if c and c.abs_change is not None:
        verb = "baisse" if c.abs_change < 0 else "hausse"
        parts.append(f"Le coût moyen des ressources est en {verb} à {c.value_text} ({c.abs_text}).")
    s = by.get("Taux de souscription")
    if s:
        parts.append(f"Le taux de souscription s'établit à {s.value_text}.")
    return " ".join(parts)
