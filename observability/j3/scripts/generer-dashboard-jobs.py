
#!/usr/bin/env python3
"""Generation du dashboard Grafana des Jobs Kubernetes."""

import argparse
import json
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("--datasource-uid", default="prometheus")
args = parser.parse_args()

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dashboards" / "jobs.json"

DS = {
    "type": "prometheus",
    "uid": args.datasource_uid
}

NS = '{namespace="mlops"}'

CONTAINERS = (
    '{namespace="mlops",container!="",container!="POD"}'
)

OWNER = """
max by(namespace,pod,owner_name) (
  kube_pod_owner{
    namespace="mlops",
    owner_kind="Job",
    owner_is_controller="true"
  } == 1
)
"""

KSM = (
    'max(up{namespace="monitoring",'
    'service="monitoring-kube-state-metrics"})'
)


# ============================================================
# 1. Expressions PromQL
# ============================================================

def per_job(metric):
    return f"max by(namespace,job_name)({metric}{NS})"


PRESENT = per_job("kube_job_info")
ACTIVE = per_job("kube_job_status_active")
SUCCEEDED = per_job("kube_job_status_succeeded")

FAILED_PODS = f"""
max by(namespace,job_name,reason)(
  kube_job_status_failed{NS}
)
"""

COMPLETE = """
max by(namespace,job_name)(
  kube_job_complete{
    namespace="mlops",condition="true"
  }
)
"""

FAILED = """
max by(namespace,job_name)(
  kube_job_failed{
    namespace="mlops",condition="true"
  }
)
"""

START = per_job("kube_job_status_start_time")
END = per_job("kube_job_status_completion_time")

DURATION = f"({END}) - ({START})"

RUNNING_DURATION = f"""
(time() - ({START}))
and on(namespace,job_name)
(({ACTIVE}) > 0)
"""


def count_jobs(expression):
    """
    Afficher zero si aucun Job ne correspond,
    uniquement lorsque la collecte KSM fonctionne.
    """
    return f"""
    (count({expression}) or vector(0))
    and on() ({KSM} == 1)
    """


def aggregate_resources(expression):
    """Associer les ressources des pods a leurs Jobs."""
    return f"""
    sum by(namespace,owner_name)(
      sum by(namespace,pod)(
        max by(namespace,pod,container)(
          {expression}
        )
      )
      * on(namespace,pod) group_left(owner_name)
      ({OWNER})
    )
    """


CPU = "1000 * (" + aggregate_resources(
    f"rate(container_cpu_usage_seconds_total{CONTAINERS}[3m])"
) + ")"

RAM = "(" + aggregate_resources(
    f"container_memory_working_set_bytes{CONTAINERS}"
) + ") / 1024^2"

RESTARTS = aggregate_resources(
    f"kube_pod_container_status_restarts_total{CONTAINERS}"
)

OOM = aggregate_resources(
    'kube_pod_container_status_last_terminated_reason'
    '{namespace="mlops",reason="OOMKilled",container!=""}'
)


# ============================================================
# 2. Fonctions de construction des panneaux
# ============================================================

panels = []
y = 0


def row(title):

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


def panel(
    title, expression, x, width,
    height=5, kind="stat",
    unit="short", legend="{{job_name}}",
    description="", decimals=0,
    mappings=None, color="blue"
):

    item = {
        "id": len(panels) + 1,
        "type": kind,
        "title": title,
        "description": description,
        "datasource": DS,
        "gridPos": {
            "x": x, "y": y,
            "w": width, "h": height
        },
        "targets": [{
            "refId": "A",
            "datasource": DS,
            "expr": expression.strip(),
            "legendFormat": legend,
            "instant": kind == "stat",
            "range": kind != "stat"
        }],
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "decimals": decimals,
                "min": 0,
                "noValue": "N/D",
                "mappings": mappings or [],
                "color": {
                    "mode": "fixed",
                    "fixedColor": color
                },
                "thresholds": {
                    "mode": "absolute",
                    "steps": [
                        {"color": "green", "value": None}
                    ]
                }
            },
            "overrides": []
        }
    }

    if kind == "stat":

        item["options"] = {
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": False
            },
            "colorMode": "value",
            "graphMode": "none",
            "textMode": "auto",
            "orientation": "auto"
        }

    else:

        item["fieldConfig"]["defaults"]["color"] = {
            "mode": "palette-classic"
        }

        item["fieldConfig"]["defaults"]["custom"] = {
            "drawStyle": "line",
            "lineWidth": 2,
            "fillOpacity": 10,
            "showPoints": "auto",
            "spanNulls": False
        }

        item["options"] = {
            "legend": {
                "displayMode": "list",
                "placement": "bottom",
                "showLegend": True
            },
            "tooltip": {
                "mode": "multi",
                "sort": "desc"
            }
        }

    panels.append(item)


# ============================================================
# 3. Vue generale
# ============================================================

row("1. Vue generale")

panel(
    "Jobs presents", count_jobs(PRESENT),
    0, 6, legend="Total",
    description="Jobs actuellement connus de Kubernetes."
)

panel(
    "Jobs actifs", count_jobs(f"({ACTIVE}) > 0"),
    6, 6, legend="Actifs"
)

panel(
    "Jobs reussis", count_jobs(f"({COMPLETE}) == 1"),
    12, 6, legend="Reussis", color="green"
)

panel(
    "Jobs en echec", count_jobs(f"({FAILED}) == 1"),
    18, 6, legend="Echecs", color="red"
)

y += 5


# ============================================================
# 4. Etat des executions
# ============================================================

row("2. Etat des executions")

panel(
    "Pods actifs par Job", ACTIVE,
    0, 8, 8, "timeseries"
)

panel(
    "Pods reussis par Job", SUCCEEDED,
    8, 8, 8, "timeseries"
)

panel(
    "Pods echoues par Job", FAILED_PODS,
    16, 8, 8, "timeseries",
    legend="{{job_name}} {{reason}}",
    description="Un pod echoue ne signifie pas "
                "necessairement un Job en echec definitif."
)

y += 8

panel(
    "Condition Complete", COMPLETE,
    0, 12, 6, color="green"
)

panel(
    "Condition Failed", FAILED,
    12, 12, 6, color="red"
)

y += 6


# ============================================================
# 5. Performance
# ============================================================

row("3. Performance")

panel(
    "Duree finale des Jobs", DURATION,
    0, 12, 6, unit="s",
    description="CompletionTime moins StartTime."
)

panel(
    "Duree des Jobs actifs", RUNNING_DURATION,
    12, 12, 6, unit="s",
    description="Duree ecoulee depuis StartTime "
                "pour les Jobs avec des pods actifs."
)

y += 6

panel(
    "Historique des durees finales", DURATION,
    0, 24, 8, "timeseries", unit="s"
)

y += 8


# ============================================================
# 6. Ressources
# ============================================================

row("4. Consommation des ressources")

panel(
    "CPU par Job", CPU,
    0, 12, 8, "timeseries",
    unit="suffix: mCPU", decimals=3,
    legend="{{owner_name}}",
    description="CPU des conteneurs rattaches au Job, "
                "calcule avec rate sur 3 minutes."
)

panel(
    "RAM par Job", RAM,
    12, 12, 8, "timeseries",
    unit="suffix: Mio", decimals=3,
    legend="{{owner_name}}",
    description="Working set memoire cumule "
                "des conteneurs du Job."
)

y += 8


# ============================================================
# 7. Stabilite
# ============================================================

row("5. Stabilite des Jobs")

panel(
    "Redemarrages des conteneurs", RESTARTS,
    0, 12, 8, "timeseries",
    legend="{{owner_name}}"
)

panel(
    "Derniere terminaison OOMKilled", OOM,
    12, 12, 8, "timeseries",
    legend="{{owner_name}}",
    description="Nombre de conteneurs dont le dernier "
                "motif de terminaison expose est OOMKilled. "
                "Ce n'est pas un compteur historique d'OOM."
)

y += 8


# ============================================================
# 8. Qualite de collecte
# ============================================================

row("6. Qualite de collecte")

panel(
    "Disponibilite Kube State Metrics", KSM,
    0, 8, 5,
    legend="KSM",
    mappings=[{
        "type": "value",
        "options": {
            "0": {"text": "DOWN", "color": "red"},
            "1": {"text": "UP", "color": "green"}
        }
    }]
)

panel(
    "Associations Job-Pod",
    count_jobs(OWNER),
    8, 8, 5,
    legend="Associations"
)

panel(
    "Echantillons KSM collectes",
    'sum(scrape_samples_scraped{'
    'namespace="monitoring",'
    'service="monitoring-kube-state-metrics"})',
    16, 8, 5,
    legend="Echantillons"
)

y += 5


# ============================================================
# 9. Journaux
# ============================================================

row("7. Journaux des entrainements")

panels.append({
    "id": len(panels) + 1,
    "type": "text",
    "title": "Collecte centralisee des journaux",
    "gridPos": {
        "x": 0, "y": y, "w": 24, "h": 5
    },
    "options": {
        "mode": "markdown",
        "content": (
            "### Loki + Grafana Alloy\n"
            "La collecte centralisee des journaux "
            "sera integree lors de la prochaine phase.\n\n"
            "Perimetre actuel : tous les Jobs du namespace "
            "`mlops`, y compris les Jobs de validation.\n\n"
            "Les compteurs instantanes concernent les Jobs "
            "encore presents dans Kubernetes. "
            "Apres leur suppression, les mesures historiques "
            "restent accessibles pendant la retention "
            "de Prometheus."
        )
    }
})


# ============================================================
# 10. Generation du dashboard JSON
# ============================================================

dashboard = {
    "id": None,
    "uid": "mlops-jobs",
    "title": "MLOps - Kubernetes Jobs Monitoring",
    "description": (
        "Supervision des Jobs Kubernetes du namespace mlops "
        "avec Kube State Metrics et cAdvisor."
    ),
    "tags": ["mlops", "kubernetes", "jobs"],
    "timezone": "Europe/Paris",
    "schemaVersion": 39,
    "version": 1,
    "editable": False,
    "refresh": "1m",
    "time": {
        "from": "now-6h",
        "to": "now"
    },
    "templating": {"list": []},
    "panels": panels
}

OUTPUT.parent.mkdir(parents=True, exist_ok=True)

OUTPUT.write_text(
    json.dumps(dashboard, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print("Dashboard genere :", OUTPUT)
print("UID :", dashboard["uid"])
print("Nombre de panneaux :", len(panels))
print("Nombre de sections :",
      sum(p["type"] == "row" for p in panels))
print("Nombre de requetes PromQL :",
      sum(len(p.get("targets", [])) for p in panels))
