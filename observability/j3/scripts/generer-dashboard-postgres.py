#!/usr/bin/env python3
"""
Dashboard PostgreSQL - Plateforme MLOps.

Generation reproductible du dashboard Grafana.
Les journaux Loki seront ajoutes dans une version ulterieure.
"""

import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--datasource-uid", required=True)
args = parser.parse_args()

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "dashboards" / "postgresql.json"

DATASOURCE = {
    "type": "prometheus",
    "uid": args.datasource_uid
}

PG = '{namespace="mlops",service="postgres-exporter"}'

DB = (
    '{namespace="mlops",service="postgres-exporter",'
    'datname="mlflow"}'
)

panels = []
y = 0


# ============================================================
# Fonctions de construction des panneaux
# ============================================================

def row(title):
    """Ajouter un titre de section."""
    global y

    panels.append({
        "id": len(panels) + 1,
        "type": "row",
        "title": title,
        "collapsed": False,
        "panels": [],
        "gridPos": {
            "x": 0, "y": y, "w": 24, "h": 1
        }
    })

    y += 1


def panel(title, query, unit="", kind="timeseries",
          x=0, width=12, height=8,
          description="", legend="", status=False,
          thresholds=None, y_min=None, y_max=None):

    """Construire un panneau Grafana avec une requete PromQL."""

    defaults = {
        "unit": unit or "short",
        "color": {"mode": "palette-classic"}
    }

    options = {}

    if kind == "stat":
        defaults["color"] = {"mode": "thresholds"}

        options = {
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": False
            },
            "colorMode": "value",
            "graphMode": "none",
            "textMode": "auto"
        }

    if status:
        defaults["mappings"] = [{
            "type": "value",
            "options": {
                "0": {"text": "DOWN", "color": "red"},
                "1": {"text": "UP", "color": "green"}
            }
        }]

        defaults["thresholds"] = {
            "mode": "absolute",
            "steps": [
                {"color": "red", "value": None},
                {"color": "green", "value": 1}
            ]
        }
    # Seuils explicites : sans eux, Grafana applique vert < 80 / rouge >= 80,
    # ce qui rend rouge une valeur "bonne" de 100 %.
    if thresholds:
        defaults["thresholds"] = {
            "mode": "absolute",
            "steps": [
                {"color": color, "value": value}
                for color, value in thresholds
            ]
        }

    if y_min is not None:
        defaults["min"] = y_min
    if y_max is not None:
        defaults["max"] = y_max
    if kind == "timeseries":
        defaults["custom"] = {
            "drawStyle": "line",
            "lineWidth": 2,
            "fillOpacity": 10,
            "spanNulls": False
        }

        options = {
            "legend": {
                "displayMode": "list",
                "placement": "bottom",
                "showLegend": True
            },
            "tooltip": {"mode": "multi"}
        }

    panels.append({
        "id": len(panels) + 1,
        "title": title,
        "description": description,
        "type": kind,
        "datasource": DATASOURCE,
        "gridPos": {
            "x": x,
            "y": y,
            "w": width,
            "h": height
        },
        "targets": [{
            "refId": "A",
            "datasource": DATASOURCE,
            "expr": query,
            "legendFormat": legend,
            "instant": kind == "stat",
            "range": kind != "stat"
        }],
        "fieldConfig": {
            "defaults": defaults,
            "overrides": []
        },
        "options": options
    })


# ============================================================
# 1. Disponibilite
# ============================================================

row("01 - Disponibilite")

panel(
    "PostgreSQL",
    f"pg_up{PG}",
    kind="stat", x=0, width=6, height=4,
    status=True,
    description="Connexion de l'exporter a PostgreSQL."
)

panel(
    "PostgreSQL Exporter",
    f"up{PG}",
    kind="stat", x=6, width=6, height=4,
    status=True,
    description="Accessibilite de l'exporter par Prometheus."
)
panel(
    "Collecteurs SQL operationnels (%)",
    f"100 * avg(pg_scrape_collector_success{PG})",
    unit="percent",
    kind="stat", x=12, width=6, height=4,
    y_min=0, y_max=100,
    thresholds=[("red", None), ("orange", 90), ("green", 100)]
)
panel(
    "Erreur de derniere collecte",
    f"pg_exporter_last_scrape_error{PG}",
    kind="stat", x=18, width=6, height=4,
    thresholds=[("green", None), ("red", 1)]
)

y += 4


# ============================================================
# 2. Connexions
# ============================================================

row("02 - Connexions PostgreSQL")

panel(
    "Connexions a la base MLflow",
    f"pg_stat_database_numbackends{DB}",
    kind="stat", x=0, width=8, height=4
)

panel(
    "Limite globale de connexions",
    f"pg_settings_max_connections{PG}",
    kind="stat", x=8, width=8, height=4
)

panel(
    "Utilisation des connexions (%)",
    f"100 * sum(pg_stat_database_numbackends{PG})"
    f" / max(pg_settings_max_connections{PG})",
    unit="percent",
    kind="stat", x=16, width=8, height=4
)

y += 4

panel(
    "Evolution des connexions MLflow",
    f"pg_stat_database_numbackends{DB}",
    x=0,
    legend="Connexions"
)

panel(
    "Sessions par etat",
    f"sum by (state) (pg_stat_activity_count{DB})",
    x=12,
    legend="{{state}}"
)

y += 8


# ============================================================
# 3. Transactions et performances
# ============================================================

row("03 - Transactions et performances")

panel(
    "Transactions validees par seconde",
    f"rate(pg_stat_database_xact_commit{DB}[5m])",
    unit="ops",
    x=0,
    legend="Commits/s"
)

panel(
    "Transactions annulees par seconde",
    f"rate(pg_stat_database_xact_rollback{DB}[5m])",
    unit="ops",
    x=12,
    legend="Rollbacks/s"
)

y += 8

hits = f"rate(pg_stat_database_blks_hit{DB}[5m])"
reads = f"rate(pg_stat_database_blks_read{DB}[5m])"

panel(
    "Taux de succes du cache PostgreSQL",
    f"100 * {hits} / ({hits} + {reads})",
    unit="percent",
    x=0,
    legend="Cache hit ratio",
    description=(
        "Pourcentage de blocs trouves dans le cache "
        "PostgreSQL. Sans activite, le ratio peut etre indefini."
    )
)

panel(
    "Duree maximale des transactions",
    f"max(pg_stat_activity_max_tx_duration{DB})",
    unit="s",
    x=12,
    legend="Duree maximale"
)

y += 8


# ============================================================
# 4. Stockage
# ============================================================

row("04 - Stockage PostgreSQL")

panel(
    "Taille de la base MLflow",
    f"pg_database_size_bytes{DB}",
    unit="bytes",
    x=0,
    legend="Taille de la base"
)

pvc = (
    '{namespace="mlops",'
    'persistentvolumeclaim="data-postgres-0"}'
)

panel(
    "Utilisation du volume PostgreSQL",
    f"100 * kubelet_volume_stats_used_bytes{pvc}"
    f" / kubelet_volume_stats_capacity_bytes{pvc}",
    unit="percent",
    x=12,
    legend="PVC utilise"
)

y += 8


# ============================================================
# 5. Ressources CPU et RAM
# ============================================================

row("05 - Ressources CPU et RAM")

postgres = (
    '{namespace="mlops",pod="postgres-0",'
    'container="postgres"}'
)

exporter = (
    '{namespace="mlops",'
    'pod=~"postgres-exporter-.*",'
    'container="postgres-exporter"}'
)

panel(
    "CPU PostgreSQL (millicores)",
    f"1000 * sum(rate(container_cpu_usage_seconds_total"
    f"{postgres}[5m]))",
    x=0,
    legend="PostgreSQL CPU"
)

panel(
    "RAM PostgreSQL",
    f"sum(container_memory_working_set_bytes{postgres})",
    unit="bytes",
    x=12,
    legend="PostgreSQL RAM"
)

y += 8

panel(
    "CPU PostgreSQL Exporter (millicores)",
    f"1000 * sum(rate(container_cpu_usage_seconds_total"
    f"{exporter}[5m]))",
    x=0,
    legend="Exporter CPU"
)

panel(
    "RAM PostgreSQL Exporter",
    f"sum(container_memory_working_set_bytes{exporter})",
    unit="bytes",
    x=12,
    legend="Exporter RAM"
)

y += 8


# ============================================================
# 6. Erreurs et verrous
# ============================================================

row("06 - Erreurs et verrous")

panel(
    "Interblocages sur la derniere heure",
    f"increase(pg_stat_database_deadlocks{DB}[1h])",
    x=0,
    legend="Deadlocks"
)

panel(
    "Nombre de verrous par type",
    f"pg_locks_count{DB}",
    x=12,
    legend="{{mode}}"
)

y += 8


# ============================================================
# 7. Qualite de la collecte
# ============================================================

row("07 - Qualite de la collecte")

panel(
    "Duree de la collecte PostgreSQL",
    f"pg_exporter_last_scrape_duration_seconds{PG}",
    unit="s",
    x=0,
    legend="Duree"
)

panel(
    "Collecteurs SQL en echec",
    f"sum(pg_scrape_collector_success{PG} == bool 0)",
    x=12,
    legend="Collecteurs en echec"
)

y += 8


# ============================================================
# 8. Journaux - section reservee pour Loki
# ============================================================

row("08 - Journaux PostgreSQL")

panels.append({
    "id": len(panels) + 1,
    "type": "text",
    "title": "Centralisation des journaux",
    "gridPos": {
        "x": 0,
        "y": y,
        "w": 24,
        "h": 4
    },
    "options": {
        "mode": "markdown",
        "content": (
            "### Journaux PostgreSQL\n\n"
            "Cette section sera completee apres "
            "l'installation de Loki et Grafana Alloy.\n\n"
            "Les panneaux Prometheus existants seront conserves."
        )
    }
})


# ============================================================
# Configuration globale du dashboard
# ============================================================

dashboard = {
    "id": None,
    "uid": "mlops-postgresql",
    "title": "MLOps - PostgreSQL Monitoring",
    "description": (
        "Observabilite PostgreSQL de la plateforme MLOps."
    ),
    "tags": [
        "mlops",
        "postgresql",
        "observability"
    ],
    "timezone": "browser",
    "schemaVersion": 39,
    "version": 2,
    "editable": False,
    "refresh": "1m",
    "time": {
        "from": "now-6h",
        "to": "now"
    },
    "templating": {"list": []},
    "annotations": {"list": []},
    "panels": panels
}

OUTPUT.parent.mkdir(parents=True, exist_ok=True)

with OUTPUT.open("w", encoding="utf-8") as file:
    json.dump(
        dashboard,
        file,
        indent=2,
        ensure_ascii=False
    )
    file.write("\n")

print("Dashboard genere :", OUTPUT)
print("UID :", dashboard["uid"])
print("Nombre de panneaux :", len(panels))
