import pandas as pd

from app.extraction.models import Record
from app.metrics import compute_metrics, trend_of
from app.validation import validate


def test_sample_has_no_validation_error(parsed):
    issues = validate(parsed.records, parsed.report_period)
    assert not [i for i in issues if i.level == "error"]


def test_source_inconsistency_is_flagged_as_warning(parsed):
    # Le bulletin publie 7,2 % pour 2022 alors que 5 302,4 / 68 864 = 7,7 %
    msgs = [i.message for i in validate(parsed.records, parsed.report_period) if i.check == "endettement"]
    assert any("2022" in m for m in msgs)


def test_sum_check_detects_error():
    recs = [Record("2026-06", "encours", "encours", 100.0, "M FCFA", "Cameroun")] + \
           [Record("2026-06", "encours", "encours", 10.0, "M FCFA", c)
            for c in ("République Centrafricaine", "Congo", "Gabon", "Guinée Equatoriale", "Tchad")] + \
           [Record("2026-06", "encours", "encours", 999.0, "M FCFA", "CEMAC")]
    assert any(i.check == "somme_encours" for i in validate(recs, "2026-06"))


def test_trend():
    assert trend_of(1.2) == "up" and trend_of(-3) == "down" and trend_of(0.0) == "flat"
    assert trend_of(None) == "n/a"


def test_monthly_variation_matches_published(metrics):
    row = metrics[(metrics.metric == "encours") & (metrics.country == "Gabon") & (metrics.period == "2026-06")]
    assert round(row.iloc[0]["pct_change"], 2) == 4.05
    assert row.iloc[0]["trend"] == "up"


def test_rate_variation_has_absolute_points(metrics):
    row = metrics[(metrics.metric == "cout_ressources") & (metrics.country == "CEMAC")
                  & (metrics.instrument == "ALL") & (metrics.period == "2026-06")].iloc[0]
    assert round(row["abs_change"], 2) == -1.44 and row["trend"] == "down"


def test_gap_in_months_gives_no_variation():
    raw = pd.DataFrame([dict(period=p, section="s", metric="m", country="CEMAC", instrument="ALL",
                             category="", value=v, unit="") for p, v in (("2026-01", 1.0), ("2026-03", 2.0))])
    assert compute_metrics(raw).empty


def test_empty_input():
    assert compute_metrics(pd.DataFrame()).empty
