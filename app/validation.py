"""Contrôles de cohérence sur les données extraites (sommes, ratios, variations publiées)."""
from __future__ import annotations

from dataclasses import dataclass

from app.config import CANONICAL_COUNTRIES
from app.extraction.models import Record
from app.extraction.pdf_parser import previous_period


@dataclass
class Issue:
    level: str  # "error" | "warning"
    check: str
    message: str


def _get(records, **kw) -> dict:
    return {(r.period, r.country, r.instrument, r.category): r.value
            for r in records if all(getattr(r, k) == v for k, v in kw.items())}


def validate(records: list[Record], period: str) -> list[Issue]:
    issues: list[Issue] = []
    enc = _get(records, metric="encours")

    # 1. somme des pays = total, pour chaque colonne
    for per in sorted({k[0] for k in enc}):
        parts = [enc.get((per, c, "ALL", "")) for c in CANONICAL_COUNTRIES]
        total = enc.get((per, "CEMAC", "ALL", ""))
        if total is not None and all(p is not None for p in parts) and abs(sum(parts) - total) > 2:
            issues.append(Issue("error", "somme_encours",
                                f"{per}: somme des pays {sum(parts):,.0f} ≠ total {total:,.0f}"))

    # 2. variation mensuelle recalculée vs publiée
    pub = _get(records, metric="variation_mensuelle_publiee")
    prev = previous_period(period)
    for (per, country, _, _), v in pub.items():
        a, b = enc.get((per, country, "ALL", "")), enc.get((prev, country, "ALL", ""))
        if a and b:
            calc = (a / b - 1) * 100
            if abs(calc - v) > 0.02:
                issues.append(Issue("warning", "variation_publiee",
                                    f"{country}: calculée {calc:.2f}% vs publiée {v:.2f}%"))

    # 3. maturités : parts ≈ 100 %
    mat = [r for r in records if r.metric == "structure_maturite_part" and r.category != "Total"]
    for per in {r.period for r in mat}:
        s = sum(r.value for r in mat if r.period == per)
        if abs(s - 100) > 0.5:
            issues.append(Issue("warning", "maturites", f"{per}: parts = {s:.1f}% (≈100 attendu)"))

    # 4. taux d'endettement = encours / PIB
    e = _get(records, metric="encours_total_md")
    p = _get(records, metric="pib_cemac_md")
    t = _get(records, metric="taux_endettement_pib")
    for k, tv in t.items():
        if k in e and k in p and p[k]:
            if abs(e[k] / p[k] * 100 - tv) > 0.15:
                issues.append(Issue("warning", "endettement",
                                    f"{k[0]}: {e[k]/p[k]*100:.2f}% calculé vs {tv}% publié"))

    # 5. détenteurs par pays : total = encours du pays
    det = [r for r in records if r.section == "detenteurs_pays" and r.metric == "detention_montant"
           and r.category == "Total"]
    for r in det:
        ref = enc.get((period, r.country, "ALL", ""))
        if ref and abs(ref / 1000 - r.value) > 0.05:
            issues.append(Issue("warning", "detenteurs_pays",
                                f"{r.country}: total détenteurs {r.value} ≠ encours {ref/1000:.2f} Md"))

    # 6. complétude minimale
    if not any(r.metric == "cout_ressources" for r in records):
        issues.append(Issue("error", "completude", "Tableau du coût des ressources absent."))
    if (period, "CEMAC", "ALL", "") not in enc:
        issues.append(Issue("error", "completude", "Encours total du mois absent."))
    return issues
