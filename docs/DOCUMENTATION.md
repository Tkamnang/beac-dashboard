# Documentation — BEAC Dashboard

## 1. Guide utilisateur

### Mettre à jour avec un nouveau bulletin
1. Déposer le PDF mensuel dans `data/uploads/` (ou `/data/uploads` en Docker), **ou** cliquer sur
   « Importer un bulletin PDF » dans le dashboard.
2. Le watchdog attend la fin de la copie, extrait, valide, stocke, recalcule les variations ;
   le dashboard se rafraîchit seul (interrogation toutes les 5 s).
3. Choisir la période dans la liste déroulante. « Exporter PDF » génère le rapport du mois affiché.

### Lire le dashboard
* **Cartes KPI** (3 colonnes, 9 indicateurs, défilement) : valeur du mois, badge de variation
  `↑ +1,98 %` (vert, hausse) / `↓ -14,80 %` (rouge, baisse) / `→` gris (stable, |var| ≤ 0,05 %),
  variation absolue en filigrane (en points pour les taux).
* **Graphiques** : carte choroplèthe des encours par pays, barres N-1/N, évolution sur 12 mois,
  coût BTA/OTA, détenteurs, maturités, taux par pays. Survol, zoom et légende interactifs.
* **Filtre pays** : agrège ou détaille détenteurs et évolution de l'encours pour un pays.
* **Tableau** : toutes les données du mois, tri et filtre natifs, export CSV.

> La variation « mois N vs N-1 » exige les deux mois. Le bulletin contient déjà mai et juin pour
> l'encours, le coût, la participation, la souscription et les échanges ; pour les autres séries
> (détenteurs, maturités) la variation apparaît dès le 2ᵉ bulletin ingéré. De même, l'historique
> « 12 mois » se construit mois après mois : un bulletin ne contient que les mois de juin des
> années passées plus mai/juin 2026.

## 2. Architecture

```
PDF ─► Document (mots positionnés) ─► parse_* ─► Record[] ─► validate ─► DB.raw_data
                                                                          │
                          dashboard / PDF ◄─ computed_metrics ◄─ compute_metrics
```

### Extraction (`app/extraction/pdf_parser.py`)
* Les nombres français (« 17 610 925 069 ») sont **ambigus en texte brut** (deux nombres ?).
  Les mots sont lus avec leurs coordonnées : écart intra-nombre ≈ 2,5 pt, entre colonnes > 9 pt
  → cellules fiables (`CELL_GAP = 6`).
* Tableaux de taux (coût, participation, souscription) : valeurs rattachées aux colonnes par
  abscisse et regroupées en 15 lignes par chaînage vertical. Cela corrige la ligne « OTA Guinée
  Equatoriale » du PDF qui est éclatée sur trois lignes (la valeur 34,71 appartient à juin-23).
* Libellés manquants (ex. « BTA » du Congo/Personnes physiques) déduits de la position.
* Chaque section est isolée : si une section échoue, un avertissement est enregistré et les autres
  sont conservées. Un PDF sans aucune donnée reconnue est rejeté.
* Sections extraites : encours par pays, encours/PIB, structure par maturité, coût des ressources,
  participation SVT, souscription, marché secondaire (+ cumul fin mai de l'encadré p.2),
  détenteurs global et par pays.

### Modèle de données (`app/db.py`)
| Table | Contenu |
|---|---|
| `data_sources` | fichier, `md5_hash` (unique), n° de bulletin, période, `version`, `is_current`, statut, notes, chemin d'archive |
| `raw_data` | format long : période, section, métrique, pays, instrument (BTA/OTA/ALL), catégorie, valeur, unité, `is_current` |
| `computed_metrics` | valeur, valeur précédente, variation absolue, variation %, tendance |

Les périodes annuelles (2019…2025) sont ancrées en décembre ; un « juin-18 » devient `2018-06`.
SQLite par défaut ; PostgreSQL via `BEAC_DATABASE_URL` (installer `psycopg2-binary`).

### Versioning et doublons
Même hash → doublon (ignoré, ou remplacé avec confirmation / `--force`). Même mois, hash
différent → `version + 1`, anciennes lignes conservées mais `is_current = false`.
Si deux bulletins se recoupent (ex. juin-25 dans les bulletins de juin et juillet), la valeur du
bulletin le plus récent l'emporte. Chaque PDF accepté est archivé dans `data/archive/`.

### Validation (`app/validation.py`)
Erreurs bloquantes : somme des pays ≠ total, encours du mois ou coût des ressources absents.
Avertissements : variation recalculée ≠ publiée, parts de maturité ≠ 100 %, taux d'endettement ≠
encours/PIB, total des détenteurs d'un pays ≠ son encours.
**Constat sur le bulletin de juin 2026** : le taux d'endettement 2022 est publié à 7,2 % alors que
5 302,4 / 68 864 = 7,7 % (le graphique de la même page affiche 7,7). Il est signalé en avertissement,
la valeur publiée est conservée telle quelle.

### Métriques (`app/metrics.py`)
Pour chaque série et chaque mois ayant un mois précédent : `pct_change = (N − N-1) / |N-1|`,
`abs_change`, `trend ∈ {up, down, flat, n/a}` (seuil `BEAC_STABLE_THRESHOLD`, 0,05 %).
Pour un taux, `abs_change` est en points de pourcentage. Couleur = signe de la variation, comme
demandé (vert hausse, rouge baisse) : une baisse du coût des ressources s'affiche donc en rouge
même si elle est favorable à l'émetteur.

### Export PDF (`app/reports/pdf_export.py`)
A4 ou A3 paysage : synthèse exécutive + tableau des KPIs, page de graphiques, annexes (pays, taux,
maturités), pied de page source/date/pagination, métadonnées PDF. Graphiques en `reportlab.graphics`
(pas de dépendance à un navigateur). Les cartes choroplèthes ne sont pas dans le PDF.

### Automatisation (`app/watcher.py`)
`watchdog` sur `data/uploads/` : attend la stabilité de la taille du fichier, ingère, journalise
(`logs/beac.log`, rotation 2 Mo × 5). Les fichiers déposés pendant l'arrêt sont rattrapés au démarrage.

## 3. Configuration (variables d'environnement)
`BEAC_DATA_DIR`, `BEAC_UPLOAD_DIR`, `BEAC_ARCHIVE_DIR`, `BEAC_EXPORT_DIR`, `BEAC_LOG_DIR`,
`BEAC_DATABASE_URL`, `BEAC_HOST`, `BEAC_PORT`, `BEAC_STABLE_THRESHOLD`.

## 4. Étendre
* **Nouveau tableau** : écrire `parse_xxx(doc, period) -> list[Record]` dans `pdf_parser.py`, l'ajouter à
  la liste `steps` de `parse_bulletin`, ajouter un test sur le PDF d'exemple. `read_rate_grid`
  est réutilisable pour tout tableau « 15 lignes × périodes ».
* **Nouveau KPI** : ajouter une ligne à `KPI_DEFS` (`dashboard/data.py`).
* **Si la BEAC change la mise en page** : les ancres sont des expressions régulières sur les titres ;
  une section introuvable produit un avertissement explicite au lieu d'une erreur silencieuse.

## 5. Limites connues
* Non extraits : matrice de ventilation par pays d'investisseur (p.10), tableaux de titrisation et de
  syndication (p.11-16), situation des marchés de capitaux (p.17, sans texte extractible) et courbes
  de taux (graphique p.5).
* Pas de migrations Alembic : le schéma est créé par `create_all`. À ajouter avant toute évolution
  de schéma en production.
* Le fond de carte choroplèthe de Plotly charge ses topojson depuis un CDN : la carte nécessite
  Internet côté navigateur.
* Processus unique (dashboard + watchdog) ; pour un déploiement multi-workers, lancer `python -m app watch`
  séparément et utiliser PostgreSQL.
* Les valeurs sont celles publiées, sans correction (ex. l'écart 2022 ci-dessus).

## 6. Tests
`pytest` : 30+ tests d'extraction (nombres ambigus, ligne éclatée, libellé manquant, rejet d'un
PDF non BEAC), validation, métriques, export PDF, watcher, et bout en bout ingestion/BDD
(doublon, force, versions, détection d'état).
