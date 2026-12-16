
#!/usr/bin/env python3

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

parser = argparse.ArgumentParser()
parser.add_argument("--datasource-uid", default="prometheus")
args = parser.parse_args()

DS = {
    "type": "prometheus",
    "uid": args.datasource_uid
}

# Recuperer les noms exacts de nos alertes personnalisees
alert_names = []

for file in sorted((ROOT / "alerts").glob("*-rules.yaml")):
    alert_names.extend(re.findall(
        r"^\s*-\s+alert:\s*([A-Za-z_][A-Za-z0-9_:]*)\s*$",
        file.read_text(),
        re.MULTILINE
    ))

if not alert_names:
    raise SystemExit("Aucune alerte personnalisee trouvee")

if len(alert_names) != len(set(alert_names)):
    raise SystemExit("Noms d'alertes dupliques detectes")

alert_regex = "|".join(sorted(alert_names))

ALERTS = 'ALERTS{alertname=~"' + alert_regex + '"}'

KSM = (
    'max(up{namespace="monitoring",'
    'service="monitoring-kube-state-metrics"})'
)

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


def panel(title, expr, x, w, h=5,
          kind="stat", unit="short",
          description="", legend="",
          thresholds=None, mappings=None,
          decimals=0, maximum=None):

    steps = thresholds or [
        {"color": "blue", "value": None}
    ]

    defaults = {
        "unit": unit,
        "decimals": decimals,
        "noValue": "N/D",
        "thresholds": {
            "mode": "absolute",
            "steps": steps
        },
        "color": {
            "mode": (
                "palette-classic"
                if kind == "timeseries"
                else "thresholds"
            )
        },
        "mappings": mappings or []
    }

    if maximum is not None:
        defaults["min"] = 0
        defaults["max"] = maximum

    options = {}

    if kind == "stat":
        options = {
            "reduceOptions": {
                "values": False,
                "calcs": ["lastNotNull"],
                "fields": ""
            },
            "colorMode": "value",
            "graphMode": "none",
            "textMode": "auto",
            "orientation": "auto",
            "justifyMode": "auto"
        }

    elif kind == "timeseries":
        defaults["custom"] = {
            "drawStyle": "line",
            "lineWidth": 2,
            "fillOpacity": 8,
            "spanNulls": False,
            "showPoints": "never"
        }

        options = {
            "legend": {
                "showLegend": True,
                "displayMode": "list",
                "placement": "bottom"
            },
            "tooltip": {"mode": "multi"}
        }

    elif kind == "table":
        options = {
            "showHeader": True,
            "cellHeight": "sm"
        }

    panels.append({
        "id": len(panels) + 1,
        "title": title,
        "description": description,
        "type": kind,
        "datasource": DS,
        "gridPos": {
            "x": x, "y": y, "w": w, "h": h
        },
        "fieldConfig": {
            "defaults": defaults,
            "overrides": []
        },
        "options": options,
        "targets": [{
            "refId": "A",
            "datasource": DS,
            "expr": expr,
            "legendFormat": legend,
            "instant": kind != "timeseries",
            "range": kind == "timeseries",
            "format": (
                "table" if kind == "table"
                else "time_series"
            )
        }]
    })


def next_line(height=5):
    global y
    y += height


HEALTH = [
    {"color": "red", "value": None},
    {"color": "green", "value": 1}
]

ZERO_OK = [
    {"color": "green", "value": None},
    {"color": "red", "value": 1}
]

PERCENT = [
    {"color": "green", "value": None},
    {"color": "orange", "value": 80},
    {"color": "red", "value": 90}
]

UP_DOWN = [{
    "type": "value",
    "options": {
        "0": {"text": "DOWN", "color": "red"},
        "1": {"text": "UP", "color": "green"}
    }
}]


def count_jobs(expr):
    return (
        f"(count({expr}) or vector(0)) "
        f"and on() ({KSM} == 1)"
    )


def memory(selector):
    return (
        "sum(max by(namespace,pod,container) ("
        "container_memory_working_set_bytes"
        f"{{{selector}}}))"
    )


def cpu(selector):
    return (
        "1000 * sum(max by(namespace,pod,container,cpu) ("
        "rate(container_cpu_usage_seconds_total"
        "{" + selector + "}[5m])))"
    )


CADVISOR = (
    'job="kubelet",metrics_path="/metrics/cadvisor",'
    'container!="",container!="POD"'
)

APPS = (
    CADVISOR
    + ',namespace="mlops",pod!~"postgres-exporter-.*"'
)

MONITORING = CADVISOR + ',namespace="monitoring"'

PG_EXPORTER = (
    CADVISOR
    + ',namespace="mlops",pod=~"postgres-exporter-.*"'
)


# 1. Disponibilite des services
row("1. Disponibilite des services MLOps")

PG = 'namespace="mlops",service="postgres-exporter"'

MINIO = (
    'namespace="mlops",service="minio-metrics",'
    'metrics_scope="cluster"'
)

MLFLOW = 'job="mlops-mlflow-health"'

for x, name, metric, selector in [
    (0, "PostgreSQL", "pg_up", PG),
    (8, "MinIO", "minio_cluster_health_status", MINIO),
    (16, "MLflow", "probe_success", MLFLOW)
]:
    expression = (
        f"min({metric}{{{selector}}} "
        f"and (up{{{selector}}} == 1))"
    )

    # Ignorer les labels propres aux metriques applicatives
    expression = (
        f"min({metric}{{{selector}}} "
        f"and on(job,instance) (up{{{selector}}} == 1))"
    )

    panel(name, expression, x, 8,
          thresholds=HEALTH, mappings=UP_DOWN,
          description="N/D si la collecte est indisponible.")

next_line()


# 2. Jobs
row("2. Jobs Kubernetes - namespace mlops")

job_metrics = [
    ("Jobs presents", 'kube_job_info{namespace="mlops"}'),
    ("Jobs actifs",
     'kube_job_status_active{namespace="mlops"} > 0'),
    ("Jobs reussis",
     'kube_job_complete{namespace="mlops",condition="true"} == 1'),
    ("Jobs echoues",
     'kube_job_failed{namespace="mlops",condition="true"} == 1')
]

for i, (name, expression) in enumerate(job_metrics):
    panel(name, count_jobs(expression), i * 6, 6,
          thresholds=ZERO_OK if i == 3 else None,
          description="Jobs actuellement connus de Kubernetes.")

next_line()


# 3. Ressources
row("3. Ressources des applications et de l'observabilite")

obs_memory = memory(MONITORING) + " + " + memory(PG_EXPORTER)
obs_cpu = cpu(MONITORING) + " + " + cpu(PG_EXPORTER)

panel("RAM applications MLOps", memory(APPS),
      0, 6, unit="bytes")

panel("RAM observabilite", obs_memory,
      6, 6, unit="bytes",
      description="Namespace monitoring + postgres-exporter.")

panel("CPU applications MLOps", cpu(APPS),
      12, 6, unit="suffix: mCPU", decimals=2)

panel("CPU observabilite", obs_cpu,
      18, 6, unit="suffix: mCPU", decimals=2)

next_line()

panel("Evolution RAM par namespace",
      'sum by(namespace) ('
      'container_memory_working_set_bytes{'
      + CADVISOR + ',namespace=~"mlops|monitoring"})',
      0, 12, h=7, kind="timeseries",
      unit="bytes", legend="{{namespace}}")

panel("Evolution CPU par namespace",
      '1000 * sum by(namespace) ('
      'rate(container_cpu_usage_seconds_total{'
      + CADVISOR + ',namespace=~"mlops|monitoring"}[5m]))',
      12, 12, h=7, kind="timeseries",
      unit="suffix: mCPU", legend="{{namespace}}")

next_line(7)


# 4. Sante du cluster
row("4. Sante et ressources du cluster")

panel("Noeuds Ready",
      'sum(max by(node) ('
      'kube_node_status_condition{'
      'condition="Ready",status="true"}))',
      0, 6)

panel("API servers collectes",
      'sum(up{job="apiserver"})',
      6, 6,
      description="Nombre de cibles API accessibles.")

panel("Kube State Metrics",
      KSM, 12, 6,
      thresholds=HEALTH, mappings=UP_DOWN)

panel("Cibles Prometheus DOWN",
      'count(up == 0) or vector(0)',
      18, 6, thresholds=ZERO_OK,
      description="Cibles connues en echec de collecte.")

next_line()

panel("RAM utilisee par noeud",
      '100 * (1 - '
      'node_memory_MemAvailable_bytes{job="node-exporter"} / '
      'node_memory_MemTotal_bytes{job="node-exporter"})',
      0, 12, h=7, kind="timeseries",
      unit="percent", maximum=100, decimals=2,
      thresholds=PERCENT, legend="{{instance}}")

panel("CPU non idle par noeud",
      '100 * (1 - avg by(instance) ('
      'rate(node_cpu_seconds_total{'
      'job="node-exporter",mode="idle"}[5m])))',
      12, 12, h=7, kind="timeseries",
      unit="percent", maximum=100, decimals=2,
      legend="{{instance}}")

next_line(7)

panel("Pression CPU PSI par noeud",
      '100 * rate(node_pressure_cpu_waiting_seconds_total'
      '{job="node-exporter"}[5m])',
      0, 24, h=7, kind="timeseries",
      unit="percent", maximum=100,
      decimals=2, legend="{{instance}}",
      description="Temps avec au moins une tache en attente CPU.")

next_line(7)


# 5. Stockage
row("5. Stockage persistant")

panel("PVC Bound",
      '(count(max by(namespace,persistentvolumeclaim) ('
      'kube_persistentvolumeclaim_status_phase'
      '{phase="Bound"} == 1)) or vector(0))'
      f' and on() ({KSM} == 1)',
      0, 6)

panel("PVC PostgreSQL",
      'max(kube_persistentvolumeclaim_status_phase'
      '{namespace="mlops",'
      'persistentvolumeclaim="data-postgres-0",phase="Bound"})',
      6, 6, thresholds=HEALTH)

panel("PVC MinIO",
      'max(kube_persistentvolumeclaim_status_phase'
      '{namespace="mlops",'
      'persistentvolumeclaim="data-minio-0",phase="Bound"})',
      12, 6, thresholds=HEALTH)

panel("PVC Prometheus",
      'max(kube_persistentvolumeclaim_status_phase'
      '{namespace="monitoring",'
      'persistentvolumeclaim=~"prometheus-.*",phase="Bound"})',
      18, 6, thresholds=HEALTH)

next_line()

panel("Utilisation des PVC",
      'max by(namespace,persistentvolumeclaim) ('
      '100 * kubelet_volume_stats_used_bytes{job="kubelet"}'
      ' / '
      'kubelet_volume_stats_capacity_bytes{job="kubelet"})',
      0, 24, h=7, kind="timeseries",
      unit="percent", maximum=100, decimals=2,
      thresholds=PERCENT,
      legend="{{namespace}} / {{persistentvolumeclaim}}")

next_line(7)


# 6. Stabilite
row("6. Stabilite des composants")

panel("Redemarrages estimes sur 1h",
      'sum by(namespace) ('
      'increase(kube_pod_container_status_restarts_total'
      '{namespace=~"mlops|monitoring|longhorn-system"}[1h]))',
      0, 12, h=7, kind="timeseries",
      decimals=1, legend="{{namespace}}")

panel("Pods par phase",
      'sum by(namespace,phase) ('
      'max by(namespace,pod,phase) ('
      'kube_pod_status_phase{'
      'namespace=~"mlops|monitoring|longhorn-system"} == 1))',
      12, 12, h=7, kind="timeseries",
      legend="{{namespace}} / {{phase}}")

next_line(7)


# 7. Alertes
row("7. Alertes personnalisees MLOps")

for x, title, labels in [
    (0, "Alertes Firing", 'alertstate="firing"'),
    (8, "Alertes critiques Firing",
     'alertstate="firing",severity="critical"'),
    (16, "Alertes Pending", 'alertstate="pending"')
]:
    expression = (
        'count(ALERTS{alertname=~"'
        + alert_regex + '",' + labels
        + '}) or vector(0)'
    )

    panel(title, expression, x, 8,
          thresholds=ZERO_OK)

next_line()

panel("Detail des alertes actives",
      ALERTS, 0, 24, h=7, kind="table",
      description="Tableau vide si aucune alerte active.")

next_line(7)


# Navigation vers les dashboards specialises
links = []

for title, uid in [
    ("PostgreSQL", "mlops-postgresql"),
    ("MinIO", "mlops-minio"),
    ("MLflow", "mlops-mlflow"),
    ("Jobs Kubernetes", "mlops-jobs"),
    ("Cluster Diagnostics", "mlops-cluster")
]:
    links.append({
        "title": title,
        "type": "link",
        "url": "/d/" + uid,
        "targetBlank": False,
        "includeVars": False,
        "keepTime": True
    })


dashboard = {
    "uid": "mlops-global",
    "title": "MLOps - Global Overview",
    "tags": ["mlops", "overview", "observability"],
    "timezone": "Europe/Paris",
    "schemaVersion": 39,
    "version": 1,
    "editable": False,
    "refresh": "1m",
    "time": {"from": "now-6h", "to": "now"},
    "links": links,
    "panels": panels
}

output = ROOT / "dashboards" / "global.json"

output.write_text(
    json.dumps(dashboard, indent=2, ensure_ascii=False)
    + "\n"
)

print("Dashboard genere :", output)
print("UID :", dashboard["uid"])
print("Panneaux :", len(panels))
print("Sections :", sum(
    p["type"] == "row" for p in panels
))
print("Requetes :", sum(
    len(p.get("targets", [])) for p in panels
))
print("Alertes couvertes :", len(alert_names))
