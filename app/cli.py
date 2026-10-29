"""Interface en ligne de commande : python -m app <commande>."""
from __future__ import annotations

import sys
from pathlib import Path

import click

from app import config, db
from app.logging_conf import setup_logging


@click.group()
def cli():
    """BEAC Dashboard — pipeline d'ingestion, dashboard et export PDF."""
    setup_logging()
    db.init_db()


@cli.command()
@click.argument("pdf", type=click.Path(exists=True, dir_okay=False))
@click.option("--force", is_flag=True, help="Ré-ingère même si le fichier est déjà connu.")
def ingest(pdf, force):
    """Ingère un bulletin PDF."""
    from app.ingestion import ingest_pdf
    res = ingest_pdf(pdf, force=force)
    click.echo(f"{res.status.upper()} — {res.message}")
    for i in res.issues:
        click.echo(f"  [{i.level}] {i.check}: {i.message}")
    for w in res.warnings:
        click.echo(f"  [warning] {w}")
    sys.exit(0 if res.status in ("ingested", "duplicate") else 1)


@cli.command()
def status():
    """Détection de l'état des données (Phase 2)."""
    from app.ingestion import list_sources
    from app.startup import check_state
    st = check_state()
    click.echo(f"État : {st.kind} — {st.n_sources} source(s), dernière période : {st.latest_period}")
    for p in st.new_files:
        click.echo(f"  nouveau fichier : {p.name}")
    src = list_sources()
    if not src.empty:
        click.echo(src.drop(columns="md5").to_string(index=False))


@cli.command()
@click.option("--host", default=config.HOST)
@click.option("--port", default=config.PORT, type=int)
@click.option("--no-watch", is_flag=True, help="Désactive la surveillance du dossier d'upload.")
def serve(host, port, no_watch):
    """Lance le dashboard (et le watchdog). Au démarrage : détecte l'état des données."""
    from app.dashboard.app import create_app
    from app.ingestion import ingest_pdf
    from app.startup import check_state
    st = check_state()
    if st.kind == "empty":
        click.echo(f"Aucune donnée. Déposez un bulletin PDF dans {config.UPLOAD_DIR} "
                   "ou importez-le depuis l'interface web.")
    else:
        for p in st.new_files:
            click.echo(f"Nouveau bulletin détecté : {p.name}")
            res = ingest_pdf(p)
            click.echo(f"  -> {res.status}: {res.message}")
    if not no_watch:
        from app.watcher import watch
        watch(block=False)
    create_app().run(host=host, port=port, debug=False)


@cli.command()
@click.option("--period", help="AAAA-MM (défaut : dernier bulletin)")
@click.option("--format", "fmt", type=click.Choice(["A4", "A3"]), default="A4")
def export(period, fmt):
    """Génère le rapport PDF."""
    from app.ingestion import list_sources, load_metrics, load_raw
    from app.reports.pdf_export import export_report
    src = list_sources()
    if src.empty:
        raise click.ClickException("Base vide : ingérez d'abord un bulletin.")
    period = period or max(src["période"])
    files = list(src[src["période"] == period]["fichier"])
    out = export_report(load_raw(), load_metrics(), period, fmt=fmt, source_files=files)
    click.echo(f"Rapport généré : {out}")


@cli.command()
def watch():
    """Surveille le dossier d'upload sans lancer le dashboard."""
    from app.watcher import watch as _watch
    _watch()


if __name__ == "__main__":
    cli()
