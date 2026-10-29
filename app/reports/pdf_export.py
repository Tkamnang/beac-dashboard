"""Export PDF (ReportLab) : synthèse exécutive, dashboard graphique, annexes, métadonnées.
Les graphiques sont dessinés avec reportlab.graphics (aucune dépendance à Kaleido/Chrome)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

from app.config import COLOR_DOWN, COLOR_FLAT, COLOR_NAVY, COLOR_SLATE, COLOR_UP, EXPORT_DIR
from app.dashboard import data as D
from app.metrics import TREND_ARROW

NAVY, SLATE = colors.HexColor(COLOR_NAVY), colors.HexColor(COLOR_SLATE)
PALETTE = [colors.HexColor(c) for c in
           ("#0B2447", "#19376D", "#576CBC", "#A5D7E8", "#64748B", "#CBD5E1")]
TREND_COLOR = {"up": COLOR_UP, "down": COLOR_DOWN, "flat": COLOR_FLAT, "n/a": COLOR_FLAT}
SOURCE = "BEAC — Statistiques mensuelles du marché des valeurs du Trésor de la CEMAC"


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], textColor=NAVY, fontSize=22, alignment=0),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], textColor=NAVY, fontSize=14),
        "body": ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=14, textColor=SLATE),
        "small": ParagraphStyle("s", parent=ss["BodyText"], fontSize=8, textColor=SLATE),
        "cell": ParagraphStyle("c", parent=ss["BodyText"], fontSize=9, leading=11),
    }


def _kpi_table(kpis, st):
    data = [["Indicateur", "Valeur", "Variation (%)", "Variation abs.", "Tendance"]]
    styles = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
              ("FONTSIZE", (0, 0), (-1, -1), 9), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
              ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
              ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")])]
    for i, k in enumerate(kpis, start=1):
        data.append([k.label, k.value_text, k.pct_text, k.abs_text, TREND_ARROW[k.trend]])
        styles.append(("TEXTCOLOR", (2, i), (4, i), colors.HexColor(TREND_COLOR[k.trend])))
        styles.append(("FONTNAME", (4, i), (4, i), "Helvetica-Bold"))
    t = Table(data, colWidths=[75 * mm, 45 * mm, 35 * mm, 40 * mm, 25 * mm], repeatRows=1)
    t.setStyle(TableStyle(styles))
    return t


def _bar_countries(snap: pd.DataFrame, w, h) -> Drawing:
    d = Drawing(w, h)
    d.add(String(0, h - 10, "Encours par pays (Md FCFA) — mois précédent vs mois courant",
                 fontSize=10, fillColor=NAVY))
    bc = VerticalBarChart()
    bc.x, bc.y, bc.width, bc.height = 40, 35, w - 60, h - 60
    bc.data = [list(snap["Mois précédent (Md FCFA)"].fillna(0)), list(snap["Encours (Md FCFA)"])]
    bc.categoryAxis.categoryNames = [c.replace("République Centrafricaine", "RCA")
                                     .replace("Guinée Equatoriale", "Guinée Eq.") for c in snap["Pays"]]
    bc.valueAxis.valueMin = 0
    bc.categoryAxis.labels.fontSize = 8
    bc.valueAxis.labels.fontSize = 8
    bc.bars[0].fillColor, bc.bars[1].fillColor = colors.HexColor("#A5D7E8"), NAVY
    d.add(bc)
    return d


def _line_chart(series: pd.DataFrame, title: str, w, h) -> Drawing:
    d = Drawing(w, h)
    d.add(String(0, h - 10, title, fontSize=10, fillColor=NAVY))
    if series.empty:
        d.add(String(40, h / 2, "Données insuffisantes", fontSize=9))
        return d
    pts = [(i, float(v)) for i, v in enumerate(series["value"])]
    if len(pts) == 1:
        pts = [(0, pts[0][1]), (1, pts[0][1])]
    lp = LinePlot()
    lp.x, lp.y, lp.width, lp.height = 40, 35, w - 70, h - 60
    lp.data = [pts]
    lp.lines[0].strokeColor, lp.lines[0].strokeWidth = NAVY, 2
    lp.lines[0].symbol = None
    lp.xValueAxis.valueSteps = list(range(len(series)))
    lp.xValueAxis.labelTextFormat = lambda v: (series["period"].iloc[int(v)]
                                               if 0 <= int(v) < len(series) else "")
    lp.xValueAxis.labels.fontSize = 7
    lp.yValueAxis.labels.fontSize = 8
    d.add(lp)
    return d


def _pie(df: pd.DataFrame, title: str, w, h) -> Drawing:
    d = Drawing(w, h)
    d.add(String(0, h - 10, title, fontSize=10, fillColor=NAVY))
    if df.empty:
        return d
    p = Pie()
    p.x, p.y, p.width, p.height = 20, 15, h - 45, h - 45
    p.data = list(df.iloc[:, 1])
    p.labels = [f"{a} ({v / sum(p.data) * 100:.1f} %)" for a, v in zip(df.iloc[:, 0], p.data)]
    p.sideLabels = True
    p.slices.fontSize = 7
    for i in range(len(p.data)):
        p.slices[i].fillColor = PALETTE[i % len(PALETTE)]
    d.add(p)
    return d


def _df_table(df: pd.DataFrame, decimals=2, col_widths=None) -> Table:
    rows = [list(df.columns)]
    for _, r in df.iterrows():
        rows.append([D.fmt(v, decimals) if isinstance(v, (int, float)) and not isinstance(v, bool)
                     else ("—" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
                     for v in r])
    t = Table(rows, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")])]))
    return t


def export_report(raw: pd.DataFrame, metrics: pd.DataFrame, period: str,
                  out_dir: Path = EXPORT_DIR, fmt: str = "A4", source_files: list[str] | None = None) -> Path:
    """Génère le rapport PDF du mois `period` (AAAA-MM). Retourne le chemin du fichier."""
    size = landscape(A3 if fmt.upper() == "A3" else A4)
    out = Path(out_dir) / f"dashboard_beac_{period}_{datetime.now():%Y%m%d_%H%M%S}.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    st = _styles()
    W, H = size
    margin = 15 * mm

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(SLATE)
        canvas.drawString(margin, 8 * mm, f"Source : {SOURCE} — période {period}")
        canvas.drawRightString(W - margin, 8 * mm,
                               f"Exporté le {datetime.now():%d/%m/%Y %H:%M} — page {doc.page}")
        canvas.restoreState()

    doc = BaseDocTemplate(str(out), pagesize=size, leftMargin=margin, rightMargin=margin,
                          topMargin=margin, bottomMargin=15 * mm,
                          title=f"Dashboard BEAC {period}", author="BEAC Dashboard",
                          subject=SOURCE)
    doc.addPageTemplates([PageTemplate("p", [Frame(margin, 15 * mm, W - 2 * margin,
                                                   H - margin - 15 * mm, id="f")], onPage=footer)])
    kpis = D.build_kpis(raw, metrics, period)
    snap = D.country_snapshot(raw, metrics, period)
    cw = (W - 2 * margin - 10 * mm) / 2
    ch = 75 * mm

    story = [Paragraph(f"Marché des valeurs du Trésor de la CEMAC — {D.period_label(period)}", st["title"]),
             Paragraph("Synthèse exécutive", st["h2"]),
             Paragraph(D.auto_summary(kpis, period), st["body"]), Spacer(1, 6 * mm),
             _kpi_table(kpis, st), PageBreak(),
             Paragraph("Tableau de bord", st["h2"])]
    charts_top = Table([[_bar_countries(snap, cw, ch),
                         _line_chart(D.time_series(raw, "encours", divisor=1000, last_n_months=12, until=period),
                                     "Encours total (Md FCFA) — 12 derniers mois disponibles", cw, ch)]])
    charts_bot = Table([[_pie(D.holders(raw, period), "Détenteurs des valeurs du Trésor (Md FCFA)", cw, ch),
                         _line_chart(D.time_series(raw, "cout_ressources", instrument="ALL", last_n_months=12,
                                                   until=period),
                                     "Coût moyen des ressources (%)", cw, ch)]])
    story += [charts_top, Spacer(1, 4 * mm), charts_bot, PageBreak(), Paragraph("Annexes", st["h2"])]
    story += [Paragraph("A. Encours par pays", st["body"]), _df_table(snap, 2), Spacer(1, 4 * mm)]
    for title, metric in (("B. Coût des ressources (%)", "cout_ressources"),
                          ("C. Taux de participation des SVT (%)", "taux_participation_svt"),
                          ("D. Taux de souscription (%)", "taux_souscription")):
        story += [Paragraph(title, st["body"]), _df_table(D.instrument_table(raw, period, metric), 2),
                  Spacer(1, 4 * mm)]
    mat = D.maturity(raw, period)
    if not mat.empty:
        story += [Paragraph("E. Structure par maturité résiduelle", st["body"]), _df_table(mat, 0)]
    story += [Spacer(1, 6 * mm), Paragraph(
        f"Métadonnées — source : {SOURCE} ; période : {period} ; fichiers : "
        f"{', '.join(source_files or ['n/d'])} ; généré par BEAC Dashboard.", st["small"])]
    doc.build(story)
    return out
