# BEAC Dashboard — marché des valeurs du Trésor de la CEMAC

Pipeline complète : **PDF BEAC → extraction → validation → base de données → variations
mensuelles → dashboard web (Plotly Dash) → export PDF**, avec mise à jour automatique
(watchdog) quand un nouveau bulletin est déposé.

Testé sur le bulletin **n° 59 – juin 2026** (`data/samples/`) : 570 valeurs extraites,
tous les contrôles de cohérence passent (un écart de la source est signalé, voir ci-dessous).

> **Périmètre des données.** Le PDF fourni est le bulletin *« Statistiques mensuelles du marché
> des valeurs du Trésor de la CEMAC »*. Il ne contient ni inflation, ni chômage, ni taux de
> change : les KPIs sont ceux du marché des titres publics (encours, coût des ressources,
> taux de souscription, participation des SVT, échanges sur le marché secondaire, détenteurs,
> maturités, encours/PIB).

## Démarrage rapide

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

python -m app ingest data/samples/Statistiques-mensuelles-juin-2026.pdf   # 1re ingestion
python -m app serve                                                       # http://127.0.0.1:8050
python -m app export --format A4                                          # PDF dans data/exports/
pytest                                                                    # tests
```

### Docker

```bash
docker compose up --build        # http://localhost:8050
```
Les données (SQLite, uploads, archives, exports, logs) vivent dans le volume `/data`.
Déposer un PDF dans `/data/uploads` déclenche l'ingestion automatique.

## Commandes

| Commande | Rôle |
|---|---|
| `python -m app ingest FICHIER.pdf [--force]` | Ingère un bulletin (`--force` : régénère un doublon) |
| `python -m app status` | État des données : vide / à jour / nouveaux fichiers |
| `python -m app serve [--no-watch]` | Au lancement détecte l'état, ingère les nouveaux PDF, lance dashboard + watchdog |
| `python -m app export [--period AAAA-MM] [--format A4\|A3]` | Rapport PDF paysage |
| `python -m app watch` | Watchdog seul |

## Comportement au lancement (Phase 2)

* base vide et aucun PDF → message demandant d'importer un PDF (bouton d'upload du dashboard ou dépôt dans `data/uploads/`) ;
* PDF présents non encore connus (hash MD5) → ingérés automatiquement ;
* PDF déjà connu → ignoré ; via l'interface, une **boîte de confirmation** propose la régénération ;
* même mois, contenu différent → nouvelle **version** (l'ancienne est conservée, marquée non courante).

## Structure

```
app/
  extraction/pdf_parser.py   lecture positionnelle des tableaux (pdfplumber)
  validation.py              contrôles de cohérence
  metrics.py                 variations N vs N-1, tendance
  db.py                      modèles SQLAlchemy (data_sources, raw_data, computed_metrics)
  ingestion.py               hash, doublons, versions, archivage, recalcul
  startup.py                 détection de l'état au lancement
  watcher.py                 surveillance du dossier d'upload
  dashboard/                 data.py (pandas), figures.py (Plotly), app.py (Dash), assets/
  reports/pdf_export.py      export ReportLab (graphiques natifs, sans Chrome/Kaleido)
  cli.py                     commandes
tests/                       extraction, validation, métriques, PDF, ingestion/BDD, watcher
docs/DOCUMENTATION.md        documentation technique et guide utilisateur
```

Voir `docs/DOCUMENTATION.md` pour le détail, les limites connues et l'ajout de nouveaux tableaux.
