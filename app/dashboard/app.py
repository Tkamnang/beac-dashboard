"""Dashboard Plotly Dash (callbacks Python uniquement, aucun JavaScript custom)."""
from __future__ import annotations

import base64
import logging
import re
from pathlib import Path

import plotly.graph_objects as go
from dash import Dash, Input, Output, State, callback_context, dash_table, dcc, html, no_update

from app import config, db
from app.config import CANONICAL_COUNTRIES, UPLOAD_DIR
from app.dashboard import data as D
from app.dashboard import figures as F
from app.ingestion import ingest_pdf, list_sources, load_metrics, load_raw
from app.metrics import TREND_ARROW
from app.reports.pdf_export import export_report

log = logging.getLogger(__name__)
TREND_CLASS = {"up": "up", "down": "down", "flat": "flat", "n/a": "na"}


def kpi_card(k: D.Kpi) -> html.Div:
    badge = html.Span(f"{TREND_ARROW[k.trend]} {k.pct_text}", className=f"badge {TREND_CLASS[k.trend]}")
    return html.Div(className="kpi", children=[
        html.Div(k.label, className="label"),
        html.Div(k.value_text, className="value"),
        html.Div([badge, html.Span(k.abs_text, className="abs")]),  # variation absolue en filigrane
    ])


def graph(id_: str) -> html.Div:
    return html.Div(className="card", children=[dcc.Graph(id=id_, config={"displaylogo": False})])


def create_app() -> Dash:
    db.init_db()
    app = Dash(__name__, title="BEAC — Valeurs du Trésor CEMAC", update_title=None,
               suppress_callback_exceptions=True,
               meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}])

    def layout():
        return html.Div([
            dcc.Interval(id="poll", interval=5000),
            dcc.Store(id="token"), dcc.Store(id="pending"),
            dcc.Download(id="download"),
            dcc.ConfirmDialog(id="confirm", message=""),
            html.Div(className="header", children=[
                html.H1("Marché des valeurs du Trésor — CEMAC (BEAC)"),
                html.Div(className="controls", children=[
                    dcc.Dropdown(id="period", clearable=False, placeholder="Période", style={"width": 190}),
                    dcc.Dropdown(id="country", clearable=False, value="CEMAC", style={"width": 230},
                                 options=[{"label": "CEMAC (agrégat)", "value": "CEMAC"}]
                                 + [{"label": c, "value": c} for c in CANONICAL_COUNTRIES]),
                    dcc.Upload(id="upload", children=html.Div("⬆ Importer un bulletin PDF"),
                               className="upload", accept=".pdf"),
                    html.Button("Exporter PDF", id="export", className="btn"),
                ]),
            ]),
            html.Div(id="status", className="status"),
            html.Div(id="msg", className="status", style={"fontWeight": "600"}),
            html.Div(id="kpis", className="kpi-grid"),
            html.Div(className="grid3", children=[graph("g-map"), graph("g-bars"), graph("g-encours")]),
            html.Div(className="grid3", children=[graph("g-cout"), graph("g-holders"), graph("g-maturity")]),
            html.Div(className="grid3", children=[graph("g-rates-cout"), graph("g-rates-part"), graph("g-rates-sub")]),
            html.Div(className="table-wrap", children=[
                html.H3("Données détaillées"),
                dash_table.DataTable(id="table", page_size=15, sort_action="native",
                                     filter_action="native", export_format="csv",
                                     style_header={"backgroundColor": config.COLOR_NAVY, "color": "white"},
                                     style_table={"overflowX": "auto"}),
            ]),
        ])

    app.layout = layout

    # ------------------------------------------------------------------ synchronisation
    @app.callback(Output("token", "data"), Input("poll", "n_intervals"), Input("confirm", "displayed"),
                  Input("upload", "contents"))
    def poll(_n, _d, _c):
        src = list_sources()
        return "empty" if src.empty else f"{len(src)}-{int(src['id'].max())}"

    @app.callback(Output("period", "options"), Output("period", "value"), Output("status", "children"),
                  Input("token", "data"), State("period", "value"))
    def selectors(_token, current):
        src = list_sources()
        if src.empty:
            return [], None, "Aucune donnée. Importez un bulletin PDF de la BEAC (bouton en haut à droite)."
        periods = sorted(set(src["période"]), reverse=True)
        opts = [{"label": D.period_label(p), "value": p} for p in periods]
        value = current if current in periods else periods[0]
        cur = src[src["courante"]].sort_values("période").iloc[-1]
        return opts, value, (f"{len(src)} fichier(s) ingéré(s) — dernier bulletin : n°{cur['bulletin']} "
                             f"({D.period_label(cur['période'])}, v{cur['version']}).")

    # ------------------------------------------------------------------ rendu principal
    @app.callback(
        Output("kpis", "children"), Output("g-map", "figure"), Output("g-bars", "figure"),
        Output("g-encours", "figure"), Output("g-cout", "figure"), Output("g-holders", "figure"),
        Output("g-maturity", "figure"), Output("g-rates-cout", "figure"),
        Output("g-rates-part", "figure"), Output("g-rates-sub", "figure"),
        Output("table", "data"), Output("table", "columns"),
        Input("period", "value"), Input("country", "value"), Input("token", "data"))
    def render(period, country, _token):
        raw, metrics = load_raw(), load_metrics()
        if not period or raw.empty:
            e = F.empty("Pas encore de données")
            return [], e, e, e, e, e, e, e, e, e, [], []
        kpis = [kpi_card(k) for k in D.build_kpis(raw, metrics, period)]
        snap = D.country_snapshot(raw, metrics, period)
        ctry = country or "CEMAC"
        holders_title = f"Détenteurs — {ctry} (Md FCFA)"
        if ctry == "CEMAC":
            enc_fig = F.line_series(raw, "encours", "Encours — CEMAC (Md FCFA, 12 derniers mois)",
                                    divisor=1000, until=period, unit="Md FCFA")
        else:
            enc_fig = _country_line(raw, ctry, period)
        tbl = raw[raw.period == period].drop(columns=["note"]).sort_values(["section", "metric"])
        if ctry != "CEMAC":
            tbl = tbl[(tbl.country == ctry) | (tbl.country == "CEMAC")]
        return (kpis, F.country_map(snap), F.country_bars(snap), enc_fig,
                F.line_series(raw, "cout_ressources", "Coût des ressources (%)",
                              instruments=("ALL", "BTA", "OTA"), until=period, unit="%"),
                F.holders_donut(D.holders(raw, period, ctry), holders_title),
                F.maturity_bars(D.maturity(raw, period)),
                F.rates_by_country(D.instrument_table(raw, period, "cout_ressources"), "Coût par pays (%)"),
                F.rates_by_country(D.instrument_table(raw, period, "taux_participation_svt"),
                                   "Participation SVT par pays (%)"),
                F.rates_by_country(D.instrument_table(raw, period, "taux_souscription"),
                                   "Souscription par pays (%)"),
                tbl.to_dict("records"), [{"name": c, "id": c} for c in tbl.columns])

    def _country_line(raw, ctry, period):
        s = D.time_series(raw, "encours", country=ctry, divisor=1000, until=period)
        if s.empty:
            return F.empty(f"Encours — {ctry}")
        fig = go.Figure(go.Scatter(x=s.period, y=s.value, mode="lines+markers"))
        fig.update_layout(title=f"Encours — {ctry} (Md FCFA)", **F.LAYOUT)
        fig.update_xaxes(type="category")
        return fig

    # ------------------------------------------------------------------ import PDF
    @app.callback(Output("pending", "data"), Output("confirm", "displayed"), Output("confirm", "message"),
                  Output("msg", "children"), Input("upload", "contents"), State("upload", "filename"),
                  prevent_initial_call=True)
    def on_upload(contents, filename):
        if not contents:
            return no_update, False, "", no_update
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename or "bulletin.pdf").name)
        dest = UPLOAD_DIR / safe
        dest.write_bytes(base64.b64decode(contents.split(",", 1)[1]))
        res = ingest_pdf(dest)
        if res.status == "duplicate":
            return str(dest), True, (f"« {safe} » est déjà en base (période {res.report_period}). "
                                     "Régénérer les données et le dashboard ?"), res.message
        return None, False, "", f"{res.status} : {res.message}"

    @app.callback(Output("msg", "children", allow_duplicate=True), Input("confirm", "submit_n_clicks"),
                  State("pending", "data"), prevent_initial_call=True)
    def on_confirm(n, pending):
        if not n or not pending:
            return no_update
        res = ingest_pdf(pending, force=True)
        return f"Régénération : {res.status} — {res.message}"

    # ------------------------------------------------------------------ export PDF
    @app.callback(Output("download", "data"), Input("export", "n_clicks"), State("period", "value"),
                  prevent_initial_call=True)
    def on_export(n, period):
        if not n or not period:
            return no_update
        src = list_sources()
        files = list(src[src["période"] == period]["fichier"])
        path = export_report(load_raw(), load_metrics(), period, source_files=files)
        return dcc.send_file(str(path))

    return app


def main():
    from app.logging_conf import setup_logging
    setup_logging()
    create_app().run(host=config.HOST, port=config.PORT, debug=False)


if __name__ == "__main__":
    main()
