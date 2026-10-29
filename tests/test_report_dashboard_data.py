from app.dashboard import data as D
from app.reports.pdf_export import export_report


def test_fmt_french():
    assert D.fmt(10219.3, 1) == "10\u202f219,3"
    assert D.fmt(-1.44, 2, True) == "-1,44"
    assert D.fmt(None) == "—"


def test_kpis(raw, metrics):
    kpis = {k.label: k for k in D.build_kpis(raw, metrics, "2026-06")}
    assert len(kpis) <= 10
    e = kpis["Encours des valeurs du Trésor"]
    assert round(e.value, 1) == 10219.3 and e.trend == "up"
    assert kpis["Coût moyen des ressources"].trend == "down"


def test_country_snapshot(raw, metrics):
    snap = D.country_snapshot(raw, metrics, "2026-06")
    assert len(snap) == 6
    assert round(snap.set_index("Pays").loc["Gabon", "Variation (%)"], 2) == 4.05


def test_pdf_export(tmp_path, raw, metrics):
    out = export_report(raw, metrics, "2026-06", out_dir=tmp_path)
    assert out.exists() and out.stat().st_size > 5000
    assert out.read_bytes().startswith(b"%PDF")
    out3 = export_report(raw, metrics, "2026-06", out_dir=tmp_path, fmt="A3")
    assert out3.exists()
