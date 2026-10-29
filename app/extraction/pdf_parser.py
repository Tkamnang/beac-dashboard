"""Extraction des tableaux du bulletin « Statistiques mensuelles du marché des valeurs
du Trésor de la CEMAC » (BEAC).

Principe : les nombres français utilisent l'espace comme séparateur de milliers
(« 17 610 925 069 » = deux nombres : 17 610 et 925 069). Le texte brut est donc ambigu.
On travaille sur les *mots positionnés* (pdfplumber) : l'écart horizontal entre deux
mots d'un même nombre (~2,5 pt) est très inférieur à l'écart entre deux colonnes (> 9 pt).
Pour les tableaux de taux, les valeurs sont rattachées aux colonnes par leur abscisse,
ce qui rend l'extraction robuste aux lignes « cassées » du PDF.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pdfplumber

from app.config import COUNTRIES
from app.extraction.models import ParseError, ParseResult, Record

log = logging.getLogger(__name__)

CELL_GAP = 6.0       # pt : écart minimal entre deux cellules
LINE_TOL = 2.5       # pt : tolérance verticale pour regrouper des mots en ligne
ROW_CHAIN_TOL = 8.0  # pt : tolérance de chaînage vertical pour les lignes de tableaux de taux

MONTHS = {
    "janvier": 1, "jan": 1, "fevrier": 2, "fev": 2, "mars": 3, "avril": 4, "avr": 4,
    "mai": 5, "juin": 6, "juillet": 7, "juil": 7, "aout": 8, "septembre": 9, "sept": 9,
    "octobre": 10, "oct": 10, "novembre": 11, "nov": 11, "decembre": 12, "dec": 12,
}
BUCKETS = ["]1s, 13s]", "]13s, 26s]", "]26s, 52s]", "]52s, 2 ans]", "]2 ans, 3 ans]",
           "]3 ans, 5 ans]", "]5 ans, 7 ans]", "Plus de 7 ans"]
COUNTRY_ORDER = ["Cameroun", "République Centrafricaine", "Congo", "Gabon",
                 "Guinée Equatoriale", "Tchad"]
HOLDER_LABELS = {
    "svt": "SVT",
    "etablissements de credit non svt": "Etablissements de crédit non SVT",
    "beac": "BEAC",
    "investisseurs institutionnels": "Investisseurs institutionnels",
    "personnes physiques": "Personnes physiques",
}
OPERATION_LABELS = {
    "achat-ventes": "Achat-ventes de titres",
    "pension-livrees": "Pension-livrées interbancaires",
    "transferts franco": "Transferts franco de titres",
}


# --------------------------------------------------------------------------- utilitaires
def norm(text: str) -> str:
    """minuscules, sans accents, apostrophes droites, espaces compactés."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("\u2019", "'").replace("\u00a0", " ").replace("\u202f", " ")
    return re.sub(r"\s+", " ", t).strip().lower()


_DASHES = {"-", "–", "—", ""}
_NUM_RE = re.compile(r"^-?\d[\d ]*(?:,\d+)?%?$")


def is_value(text: str) -> bool:
    t = (text or "").replace("\u00a0", " ").replace("\u202f", " ").strip()
    return t in _DASHES or bool(_NUM_RE.match(t))


def parse_number(text: str | None) -> float | None:
    """'1 019 930' -> 1019930.0 ; '-0,29%' -> -0.29 ; '-' -> None."""
    if text is None:
        return None
    t = text.replace("\u00a0", " ").replace("\u202f", " ").strip()
    if t in _DASHES:
        return None
    t = t.rstrip("%").strip().replace(" ", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def parse_period(token: str) -> str | None:
    """'juin-26*' -> '2026-06' ; '2019' -> '2019-12' ; sinon None."""
    t = norm(token).rstrip("*").strip()
    if re.fullmatch(r"\d{4}", t):
        return f"{t}-12"
    m = re.fullmatch(r"([a-z]+)[-\s]*(\d{2}|\d{4})", t)
    if not m or m.group(1) not in MONTHS:
        return None
    year = int(m.group(2))
    year += 2000 if year < 100 else 0
    return f"{year:04d}-{MONTHS[m.group(1)]:02d}"


def previous_period(period: str) -> str:
    y, m = int(period[:4]), int(period[5:7])
    return f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"


def canonical_country(label: str) -> str | None:
    key = norm(label).upper()
    for k, (_, canon) in COUNTRIES.items():
        if norm(k).upper() == key:
            return canon
    return None


# --------------------------------------------------------------------------- mise en page
@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Cell:
    text: str
    x0: float
    x1: float

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Line:
    top: float
    cells: list[Cell]
    words: list[Word]

    @property
    def texts(self) -> list[str]:
        return [c.text for c in self.cells]

    @property
    def label(self) -> str:
        return norm(self.cells[0].text) if self.cells else ""


@dataclass
class Page:
    index: int
    words: list[Word]
    lines: list[Line]

    def text(self) -> str:
        return " ".join(" ".join(l.texts) for l in self.lines)


def _group_lines(words: list[Word]) -> list[Line]:
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.top, w.x0)):
        if rows and abs(rows[-1][0].top - w.top) <= LINE_TOL:
            rows[-1].append(w)
        else:
            rows.append([w])
    lines = []
    for ws in rows:
        ws.sort(key=lambda w: w.x0)
        groups: list[list[Word]] = [[ws[0]]]
        for w in ws[1:]:
            if w.x0 - groups[-1][-1].x1 > CELL_GAP:
                groups.append([w])
            else:
                groups[-1].append(w)
        cells = [Cell(" ".join(x.text for x in g), g[0].x0, g[-1].x1) for g in groups]
        lines.append(Line(top=ws[0].top, cells=cells, words=ws))
    return lines


class Document:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.pages: list[Page] = []
        with pdfplumber.open(self.path) as pdf:
            for i, p in enumerate(pdf.pages):
                words = [Word(w["text"], w["x0"], w["x1"], w["top"], w["bottom"])
                         for w in p.extract_words()]
                self.pages.append(Page(i, words, _group_lines(words)))

    def find(self, pattern: str, start_page: int = 0) -> tuple[int, int]:
        """(page, ligne) de la première ligne dont le texte normalisé matche `pattern`."""
        rx = re.compile(pattern)
        for page in self.pages[start_page:]:
            for j, line in enumerate(page.lines):
                if rx.search(norm(" ".join(line.texts))):
                    return page.index, j
        raise ParseError(f"Section introuvable dans le PDF : /{pattern}/")

    def full_text(self) -> str:
        return norm(" ".join(p.text() for p in self.pages))


# --------------------------------------------------------------------------- en-tête bulletin
def detect_report(doc: Document) -> tuple[int | None, str]:
    text = doc.full_text()
    m = re.search(r"n°\s*(\d+)\s*/\s*([a-z]+)\s*(\d{4})", text)
    if m and m.group(2) in MONTHS:
        return int(m.group(1)), f"{int(m.group(3)):04d}-{MONTHS[m.group(2)]:02d}"
    m = re.search(r"\(([a-z]+)\s+(\d{4})\)", text)
    if m and m.group(1) in MONTHS:
        return None, f"{int(m.group(2)):04d}-{MONTHS[m.group(1)]:02d}"
    p = parse_period(re.sub(r"statistiques-mensuelles-", "", norm(doc.path.stem)))
    if p:
        return None, p
    raise ParseError("Impossible de déterminer le mois du bulletin.")


# --------------------------------------------------------------------------- sections
def parse_encours_pays(doc: Document, period: str) -> list[Record]:
    pi, li = doc.find(r"evolution de l'encours des valeurs du tresor \(en millions")
    lines = doc.pages[pi].lines
    hdr = next((j for j in range(li, len(lines)) if lines[j].label == "pays"), None)
    if hdr is None:
        raise ParseError("En-tête « PAYS » introuvable (encours par pays).")
    periods = [parse_period(t) for t in lines[hdr].texts[1:]]
    if None in periods:
        raise ParseError(f"Périodes illisibles : {lines[hdr].texts}")
    n = len(periods)
    out: list[Record] = []
    for line in lines[hdr + 1:]:
        name = line.label.upper()
        country = canonical_country(line.cells[0].text)
        if country is None and name != "TOTAL":
            continue
        country = country or "CEMAC"
        vals = line.texts[1:]
        if len(vals) not in (n, n + 1):
            raise ParseError(f"Ligne {line.texts} : {len(vals)} valeurs, {n} attendues.")
        for per, v in zip(periods, vals[:n]):
            num = parse_number(v)
            if num is not None:
                out.append(Record(per, "encours", "encours", num, "M FCFA", country))
        if len(vals) == n + 1:
            num = parse_number(vals[n])
            if num is not None:
                out.append(Record(period, "encours", "variation_mensuelle_publiee", num,
                                  "%", country, note="publiée par la BEAC"))
        if name == "TOTAL":
            break
    if sum(1 for r in out if r.metric == "encours" and r.country == "CEMAC") != n:
        raise ParseError("Ligne « Total » incomplète (encours par pays).")
    return out


def parse_encours_pib(doc: Document, period: str) -> list[Record]:
    pi, li = doc.find(r"encours des valeurs du tresor\s*/\s*pib")
    lines = doc.pages[pi].lines
    hdr = None
    for j in range(li + 1, len(lines)):
        ps = [parse_period(t) for t in lines[j].texts]
        if len(ps) >= 6 and None not in ps:
            hdr, periods = j, ps
            break
    if hdr is None:
        raise ParseError("En-tête annuel introuvable (encours/PIB).")
    n = len(periods)
    rows: list[list[str]] = []
    for line in lines[hdr + 1:]:
        tail = line.texts[-n:]
        if len(tail) == n and all(is_value(t) and t.strip() not in _DASHES for t in tail):
            rows.append(tail)
        if len(rows) == 3:
            break
    if len(rows) < 3:
        raise ParseError("Lignes encours/PIB/taux d'endettement incomplètes.")
    names = [("encours_total_md", "Md FCFA"), ("pib_cemac_md", "Md FCFA"),
             ("taux_endettement_pib", "%")]
    out = []
    for (metric, unit), row in zip(names, rows):
        for per, v in zip(periods, row):
            num = parse_number(v)
            if num is not None:
                note = "valeur annuelle ancrée en décembre" if per.endswith("-12") else ""
                out.append(Record(per, "encours_pib", metric, num, unit, note=note))
    return out


def parse_maturites(doc: Document, period: str) -> list[Record]:
    pi, li = doc.find(r"structure de l'encours des valeurs du tresor de la cemac")
    lines = doc.pages[pi].lines
    periods = None
    rows: list[list[str]] = []
    for line in lines[li + 1:]:
        if "cout des ressources" in norm(" ".join(line.texts)):
            break
        ps = [parse_period(t) for t in line.texts]
        if periods is None and len(ps) == 2 and None not in ps:
            periods = ps
            continue
        t = line.texts
        if len(t) >= 4 and t[-3].endswith("%") and t[-1].endswith("%") and is_value(t[-4]):
            rows.append(t[-4:])
    if periods is None or len(rows) != len(BUCKETS) + 1:
        raise ParseError(f"Structure par maturité : {len(rows)} lignes (attendu {len(BUCKETS)+1}).")
    out = []
    for label, (v1, p1, v2, p2) in zip(BUCKETS + ["Total"], rows):
        for per, vol, pct in ((periods[0], v1, p1), (periods[1], v2, p2)):
            nv, npct = parse_number(vol), parse_number(pct)
            out.append(Record(per, "maturite", "structure_maturite_volume",
                              nv if nv is not None else 0.0, "M FCFA", category=label))
            out.append(Record(per, "maturite", "structure_maturite_part",
                              npct if npct is not None else 0.0, "%", category=label))
    return out


def _cluster_by_y(words: list[Word], tol: float = ROW_CHAIN_TOL) -> list[list[Word]]:
    clusters: list[list[Word]] = []
    last_top = None
    for w in sorted(words, key=lambda w: w.top):
        if clusters and last_top is not None and w.top - last_top <= tol:
            clusters[-1].append(w)
        else:
            clusters.append([w])
        last_top = w.top
    return clusters


def read_rate_grid(doc: Document, anchor: str) -> tuple[list[str], list[list[float | None]]]:
    """Lit un tableau de taux « BTA / 6 pays / OTA / 6 pays / Moyenne générale ».

    Retourne (périodes, grille[15][nb_périodes]) ; None = « - » (pas d'émission).
    """
    pi, li = doc.find(anchor)
    page = doc.pages[pi]
    lines = page.lines
    hdr = periods = None
    for j in range(li, len(lines)):
        ps = [parse_period(t) for t in lines[j].texts]
        if len(ps) >= 5 and None not in ps:
            hdr, periods = j, ps
            break
    if hdr is None:
        raise ParseError(f"En-tête de période introuvable après /{anchor}/")
    hdr_line = lines[hdr]
    centers = [c.xc for c in hdr_line.cells]
    hdr_bottom = max(w.bottom for w in hdr_line.words)
    moy = next((l for l in lines[hdr + 1:] if l.label.startswith("moyenne generale")), None)
    if moy is None:
        raise ParseError("Ligne « Moyenne générale » introuvable.")
    x_split = centers[0] - 18

    region = [w for w in page.words if hdr_bottom - 1 < w.top <= moy.top + 4]
    values = [w for w in region if w.xc >= x_split and is_value(w.text)]
    labels = [w for w in region if w.xc < x_split]
    clusters = _cluster_by_y(values)
    if len(clusters) != 15:
        raise ParseError(f"Tableau de taux : {len(clusters)} lignes détectées, 15 attendues.")

    grid: list[list[float | None]] = []
    for cl in clusters:
        row: list[float | None] = [None] * len(periods)
        for w in cl:
            j = min(range(len(centers)), key=lambda k: abs(centers[k] - w.xc))
            if abs(centers[j] - w.xc) > 25:
                continue
            num = parse_number(w.text)
            if num is not None:
                if row[j] is not None:
                    raise ParseError(f"Deux valeurs dans la même cellule ({w.text}).")
                row[j] = num
        grid.append(row)

    # garde-fou : les libellés BTA / OTA doivent tomber sur les lignes 0 et 7
    tops = [sum(w.top for w in cl) / len(cl) for cl in clusters]
    for lab, expected in (("BTA", 0), ("OTA", 7)):
        cand = [w for w in labels if w.text == lab]
        if not cand:
            raise ParseError(f"Libellé {lab} introuvable.")
        got = min(range(15), key=lambda k: abs(tops[k] - cand[0].top))
        if got != expected:
            raise ParseError(f"Libellé {lab} associé à la ligne {got} au lieu de {expected}.")
    return periods, grid


def _grid_to_records(periods, grid, section, metric, unit) -> list[Record]:
    out: list[Record] = []
    layout = [("BTA", "CEMAC")] + [("BTA", c) for c in COUNTRY_ORDER] \
        + [("OTA", "CEMAC")] + [("OTA", c) for c in COUNTRY_ORDER] + [("ALL", "CEMAC")]
    for (instrument, country), row in zip(layout, grid):
        for per, v in zip(periods, row):
            if v is not None:
                out.append(Record(per, section, metric, v, unit, country, instrument))
    return out


def parse_rate_tables(doc: Document) -> list[Record]:
    out: list[Record] = []
    specs = [
        (r"evolution du cout des ressources", "cout", "cout_ressources", "%"),
        (r"^1- evolution des taux de participation", "participation", "taux_participation_svt", "%"),
        (r"evolution des taux de souscription", "souscription", "taux_souscription", "%"),
    ]
    for anchor, section, metric, unit in specs:
        periods, grid = read_rate_grid(doc, anchor)
        out += _grid_to_records(periods, grid, section, metric, unit)
    return out


def parse_echanges(doc: Document, period: str) -> list[Record]:
    pi, li = doc.find(r"evolution des echanges sur le marche secondaire")
    lines = doc.pages[pi].lines
    out: list[Record] = []
    end_period = period
    for line in lines[li:]:
        m = re.search(r"jan-\d{2}\s*[–-]\s*([a-z]+-\d{2})", norm(" ".join(line.texts)))
        if m and parse_period(m.group(1)):
            end_period = parse_period(m.group(1))
    found = 0
    for line in lines[li:]:
        key = next((k for k in OPERATION_LABELS if line.label.startswith(k)), None)
        if key is None:
            continue
        vals = line.texts[1:]
        if len(vals) != 6:
            raise ParseError(f"Marché secondaire : {line.texts}")
        found += 1
        cat = OPERATION_LABELS[key]
        names = [("echanges_nombre", "opérations"), ("echanges_valeur_especes", "Md FCFA"),
                 ("echanges_valeur_nominale", "Md FCFA")]
        for per, note, chunk in (("2020-12", "année 2020", vals[:3]),
                                 (end_period, "cumul depuis janvier", vals[3:])):
            for (metric, unit), v in zip(names, chunk):
                num = parse_number(v)
                if num is not None:
                    out.append(Record(per, "secondaire", metric, num, unit,
                                      category=cat, note=note))
    if found != 3:
        raise ParseError(f"Marché secondaire : {found}/3 lignes trouvées.")

    # Cumul fin du mois précédent (encadré de la page 2) -> variation mensuelle
    text = doc.full_text()
    patterns = {
        "Achat-ventes de titres": r"achat\s*[-–—]\s*vente\s*:\s*de\s*([\d ,]+?)\s*a\s*([\d ,]+?)\s*milliards",
        "Pension-livrées interbancaires": r"pension livree interbancaire\s*:\s*de\s*([\d ,]+?)\s*a\s*([\d ,]+?)\s*milliards",
        "Transferts franco de titres": r"transfert franco\s*:\s*de\s*([\d ,]+?)\s*a\s*([\d ,]+?)\s*milliards",
    }
    for cat, rx in patterns.items():
        m = re.search(rx, text)
        if m:
            prev = parse_number(m.group(1))
            if prev is not None:
                out.append(Record(previous_period(period), "secondaire",
                                  "echanges_valeur_nominale", prev, "Md FCFA", category=cat,
                                  note="cumul fin du mois précédent (encadré p.2)"))
    return out


def parse_detenteurs_global(doc: Document, period: str) -> list[Record]:
    pi, li = doc.find(r"structure globale des detenteurs")
    out: list[Record] = []
    periods = None
    cat = None
    stop = re.compile(r"structure des detenteurs des valeurs du tresor de la cemac par emetteur")
    for page in doc.pages[pi:]:
        start = li + 1 if page.index == pi else 0
        for line in page.lines[start:]:
            if stop.search(norm(" ".join(line.texts))):
                return _check_holders(out)
            ps = [parse_period(t) for t in line.texts]
            if periods is None and len(ps) == 2 and None not in ps:
                periods = ps
                continue
            lab = line.label
            vals = line.texts[1:]
            if periods is None or len(vals) != 4 or not all(is_value(v) for v in vals):
                continue
            if lab in HOLDER_LABELS:
                cat, inst = HOLDER_LABELS[lab], "ALL"
            elif lab == "total general":
                cat, inst = "Total", "ALL"
            elif lab in ("bta", "ota") and cat:
                inst = lab.upper()
            else:
                continue
            for per, mt, pc in ((periods[0], vals[0], vals[1]), (periods[1], vals[2], vals[3])):
                out.append(Record(per, "detenteurs", "detention_montant",
                                  parse_number(mt) or 0.0, "Md FCFA", "CEMAC", inst, cat))
                out.append(Record(per, "detenteurs", "detention_part",
                                  parse_number(pc) or 0.0, "%", "CEMAC", inst, cat))
    return _check_holders(out)


def _check_holders(out: list[Record]) -> list[Record]:
    if not out:
        raise ParseError("Structure globale des détenteurs vide.")
    return out


def parse_detenteurs_pays(doc: Document, period: str) -> list[Record]:
    pi, li = doc.find(r"structure des detenteurs des valeurs du tresor de la cemac par emetteur")
    out: list[Record] = []
    country = cat = last = None
    title = re.compile(r"^(cameroun|republique centrafricaine|congo|gabon|guinee equatoriale|tchad)\s*\(")
    stop = re.compile(r"^d-\s*ventilation")
    for page in doc.pages[pi:]:
        start = li + 1 if page.index == pi else 0
        for line in page.lines[start:]:
            joined = norm(" ".join(line.texts))
            if stop.search(joined):
                return out
            m = title.match(joined)
            if m:
                country = canonical_country(m.group(1))
                cat = last = None
                continue
            if country is None:
                continue
            t = line.texts
            lab = line.label
            if lab == "total" and len(t) >= 2:
                out.append(Record(period, "detenteurs_pays", "detention_montant",
                                  parse_number(t[1]) or 0.0, "Md FCFA", country, "ALL", "Total"))
                if len(t) >= 3:
                    out.append(Record(period, "detenteurs_pays", "detention_part",
                                      parse_number(t[2]) or 0.0, "%", country, "ALL", "Total"))
                country = None
                continue
            if lab in HOLDER_LABELS:
                cat, inst, vals = HOLDER_LABELS[lab], "ALL", t[1:]
                last = "cat"
            elif lab in ("bta", "ota") and cat:
                inst, vals, last = lab.upper(), t[1:], lab
            elif len(t) == 2 and all(is_value(x) for x in t) and cat:
                # libellé manquant dans le PDF : BTA juste après la catégorie, sinon OTA
                inst = "BTA" if last == "cat" else "OTA"
                vals, last = t, inst.lower()
            else:
                continue
            if not vals or not is_value(vals[0]):
                continue
            out.append(Record(period, "detenteurs_pays", "detention_montant",
                              parse_number(vals[0]) or 0.0, "Md FCFA", country, inst, cat))
            if len(vals) >= 2 and is_value(vals[1]):
                out.append(Record(period, "detenteurs_pays", "detention_part",
                                  parse_number(vals[1]) or 0.0, "%", country, inst, cat))
    return out


# --------------------------------------------------------------------------- point d'entrée
def parse_bulletin(pdf_path: str | Path) -> ParseResult:
    """Parse un bulletin PDF complet. Lève ParseError si la structure est inattendue."""
    doc = Document(Path(pdf_path))
    bulletin_no, period = detect_report(doc)
    result = ParseResult(bulletin_no=bulletin_no, report_period=period)
    steps = [
        ("encours par pays", lambda: parse_encours_pays(doc, period)),
        ("encours / PIB", lambda: parse_encours_pib(doc, period)),
        ("structure par maturité", lambda: parse_maturites(doc, period)),
        ("tableaux de taux", lambda: parse_rate_tables(doc)),
        ("marché secondaire", lambda: parse_echanges(doc, period)),
        ("détenteurs (global)", lambda: parse_detenteurs_global(doc, period)),
        ("détenteurs (par pays)", lambda: parse_detenteurs_pays(doc, period)),
    ]
    for name, fn in steps:
        try:
            recs = fn()
            result.records += recs
            log.info("Extraction « %s » : %d valeurs", name, len(recs))
        except ParseError as exc:
            msg = f"Section « {name} » non extraite : {exc}"
            log.error(msg)
            result.warnings.append(msg)
    if not result.records:
        raise ParseError("Aucune donnée extraite : ce PDF n'est pas un bulletin BEAC reconnu.")
    # dédoublonnage (dernière occurrence gagnante)
    unique = {r.key(): r for r in result.records}
    result.records = list(unique.values())
    return result
