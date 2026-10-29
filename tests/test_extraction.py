import pytest

from app.extraction.pdf_parser import parse_number, parse_period, previous_period


def val(raw, **kw):
    df = raw
    for k, v in kw.items():
        df = df[df[k] == v]
    assert len(df) == 1, f"{kw} -> {len(df)} lignes"
    return df.iloc[0]["value"]


@pytest.mark.parametrize("text,expected", [("1 019 930", 1019930.0), ("-0,29%", -0.29), ("-", None),
                                           ("12,9", 12.9), ("1471,44", 1471.44), ("\u202f2 085,2", 2085.2)])
def test_parse_number(text, expected):
    assert parse_number(text) == expected


def test_parse_period():
    assert parse_period("juin-26") == "2026-06"
    assert parse_period("juin-18*") == "2018-06"
    assert parse_period("Juin-26") == "2026-06"
    assert parse_period("2019") == "2019-12"
    assert parse_period("PAYS") is None
    assert previous_period("2026-01") == "2025-12"


def test_report_header(parsed):
    assert parsed.report_period == "2026-06"
    assert parsed.bulletin_no == 59
    assert parsed.warnings == []


def test_encours_ambiguous_numbers_split_correctly(raw):
    # « 17 610 925 069 » = deux nombres distincts
    assert val(raw, metric="encours", country="Congo", period="2018-06") == 17610
    assert val(raw, metric="encours", country="Congo", period="2021-06") == 925069
    assert val(raw, metric="encours", country="CEMAC", period="2026-06") == 10219306


def test_published_monthly_variation(raw):
    assert val(raw, metric="variation_mensuelle_publiee", country="Gabon") == 4.05
    assert val(raw, metric="variation_mensuelle_publiee", country="Guinée Equatoriale") == -2.46


def test_rate_tables_averages(raw):
    kw = dict(country="CEMAC", instrument="ALL")
    assert val(raw, metric="cout_ressources", period="2026-05", **kw) == 9.73
    assert val(raw, metric="cout_ressources", period="2026-06", **kw) == 8.29
    assert val(raw, metric="taux_participation_svt", period="2026-06", **kw) == 20.13
    assert val(raw, metric="taux_souscription", period="2026-06", **kw) == 72.44


def test_broken_row_is_realigned_by_x_position(raw):
    # La ligne OTA Guinée Equatoriale est éclatée sur 3 lignes dans le PDF
    assert val(raw, metric="taux_souscription", country="Guinée Equatoriale",
               instrument="OTA", period="2023-06") == 34.71


def test_dash_means_no_record(raw):
    q = raw[(raw.metric == "cout_ressources") & (raw.country == "République Centrafricaine")
            & (raw.instrument == "BTA") & (raw.period == "2026-06")]
    assert q.empty


def test_missing_label_infers_bta_ota(raw):
    q = raw[(raw.section == "detenteurs_pays") & (raw.metric == "detention_montant")
            & (raw.country == "Congo") & (raw.category == "Personnes physiques")]
    got = {r.instrument: r.value for r in q.itertuples()}
    assert got == {"ALL": 152.0, "BTA": 31.31, "OTA": 120.69}


def test_global_holders(raw):
    assert val(raw, section="detenteurs", metric="detention_montant", category="SVT",
               instrument="ALL", period="2026-06") == 6500.5


def test_maturity_and_secondary(raw):
    assert val(raw, metric="structure_maturite_volume", category="]52s, 2 ans]", period="2026-06") == 2350526
    assert val(raw, metric="echanges_valeur_nominale", category="Achat-ventes de titres",
               period="2026-05") == 1854.5
    assert val(raw, metric="echanges_valeur_nominale", category="Achat-ventes de titres",
               period="2026-06") == 2570.5


def test_not_a_bulletin_is_rejected(tmp_path):
    from reportlab.pdfgen import canvas
    from app.extraction.models import ParseError
    from app.extraction.pdf_parser import parse_bulletin
    p = tmp_path / "x.pdf"
    c = canvas.Canvas(str(p)); c.drawString(100, 700, "Facture 2026"); c.save()
    with pytest.raises(ParseError):
        parse_bulletin(p)
