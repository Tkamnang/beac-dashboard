"""Construction des figures Plotly (aucune logique métier ici : voir app.dashboard.data)."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from app.config import COLOR_NAVY, ISO3
from app.dashboard import data as D

LAYOUT = dict(template="plotly_white", margin=dict(l=40, r=10, t=40, b=30),
              font=dict(family="Inter, Segoe UI, Arial", size=12), height=330)
SEQ = ["#0B2447", "#19376D", "#576CBC", "#A5D7E8", "#64748B", "#CBD5E1"]


def empty(title: str) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text="Pas encore de données", showarrow=False, font=dict(size=14))
    fig.update_layout(title=title, **LAYOUT)
    return fig


def line_series(raw, metric, title, instruments=("ALL",), divisor=1.0, until=None, unit="") -> go.Figure:
    fig = go.Figure()
    for inst in instruments:
        s = D.time_series(raw, metric, instrument=inst, divisor=divisor, last_n_months=12, until=until)
        if not s.empty:
            fig.add_scatter(x=s.period, y=s.value, mode="lines+markers",
                            name={"ALL": "Moyenne", "BTA": "BTA", "OTA": "OTA"}[inst],
                            hovertemplate="%{x}<br>%{y:,.2f} " + unit + "<extra></extra>")
    if not fig.data:
        return empty(title)
    fig.update_layout(title=title, **LAYOUT, legend=dict(orientation="h", y=-0.2))
    fig.update_xaxes(type="category")
    return fig


def country_map(snap: pd.DataFrame, title="Encours par pays (Md FCFA)") -> go.Figure:
    if snap.empty:
        return empty(title)
    df = snap.copy()
    df["iso"] = df["Pays"].map(ISO3)
    fig = px.choropleth(df, locations="iso", color="Encours (Md FCFA)", hover_name="Pays",
                        hover_data={"iso": False, "Variation (%)": ":.2f"},
                        color_continuous_scale=["#CBD5E1", COLOR_NAVY], scope="africa")
    fig.update_geos(fitbounds="locations", visible=False, showcountries=True, countrycolor="#94A3B8")
    fig.update_layout(title=title, **LAYOUT)
    return fig


def country_bars(snap: pd.DataFrame) -> go.Figure:
    if snap.empty:
        return empty("Encours par pays")
    fig = go.Figure()
    fig.add_bar(x=snap["Pays"], y=snap["Mois précédent (Md FCFA)"], name="Mois précédent",
                marker_color="#A5D7E8")
    fig.add_bar(x=snap["Pays"], y=snap["Encours (Md FCFA)"], name="Mois courant", marker_color=COLOR_NAVY)
    fig.update_layout(title="Encours par pays (Md FCFA)", barmode="group", **LAYOUT,
                      legend=dict(orientation="h", y=-0.25))
    return fig


def holders_donut(h: pd.DataFrame, title="Détenteurs (Md FCFA)") -> go.Figure:
    if h.empty:
        return empty(title)
    fig = go.Figure(go.Pie(labels=h["Détenteur"], values=h["Md FCFA"], hole=0.55,
                           marker=dict(colors=SEQ), sort=False))
    fig.update_layout(title=title, **LAYOUT)
    return fig


def maturity_bars(m: pd.DataFrame) -> go.Figure:
    if m.empty:
        return empty("Structure par maturité")
    fig = px.bar(m, x="Maturité résiduelle", y="M FCFA", color_discrete_sequence=[COLOR_NAVY])
    fig.update_layout(title="Maturité résiduelle de l'encours (M FCFA)", **LAYOUT)
    return fig


def rates_by_country(t: pd.DataFrame, title: str) -> go.Figure:
    if t.empty:
        return empty(title)
    fig = go.Figure()
    for col, color in (("BTA N", "#576CBC"), ("OTA N", COLOR_NAVY)):
        fig.add_bar(x=t["Pays"], y=t[col], name=col[:3], marker_color=color)
    fig.update_layout(title=title, barmode="group", **LAYOUT, legend=dict(orientation="h", y=-0.25))
    return fig
