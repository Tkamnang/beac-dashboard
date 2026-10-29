"""Structures de données partagées par l'extraction, la validation et le stockage."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Record:
    """Une observation élémentaire (format « long »).

    period      : mois de référence AAAA-MM (les valeurs annuelles sont ancrées en décembre)
    section     : section du bulletin (encours, cout, participation, ...)
    metric      : nom de la métrique
    country     : pays, ou « CEMAC » pour les agrégats
    instrument  : BTA, OTA ou ALL
    category    : sous-catégorie (type de détenteur, tranche de maturité, type d'opération)
    """

    period: str
    section: str
    metric: str
    value: float
    unit: str
    country: str = "CEMAC"
    instrument: str = "ALL"
    category: str = ""
    note: str = ""

    def key(self) -> tuple:
        return (self.period, self.section, self.metric, self.country,
                self.instrument, self.category)


@dataclass
class ParseResult:
    bulletin_no: int | None
    report_period: str  # AAAA-MM
    records: list[Record] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class ParseError(RuntimeError):
    """Le PDF ne correspond pas à la structure attendue."""
