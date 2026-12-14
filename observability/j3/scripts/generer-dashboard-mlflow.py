
#!/usr/bin/env python3
"""
Dashboard as Code - MLOps MLflow Monitoring.

Sources :
- Blackbox Exporter
- cAdvisor
- Kube State Metrics
- Exporter PostgreSQL
- Metriques natives MinIO
"""

import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--datasource-uid", default="prometheus")
args = parser.parse_args()

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT = BASE_DIR / "dashboards" / "mlflow.json"

DS = {
    "type": "prometheus",
    "uid": args.datasource_uid
}

# ============================================================
# 1. Selecteurs PromQL
# ============================================================

JOB = '{job="mlops-mlflow-health"}'

CONTAINER = (
    '{namespace="mlops",'
    'pod=~"mlflow-.*",container="mlflow"}'
)

DEPLOYMENT = (
    '{namespace="mlops",deployment="mlflow"}'
)

BLACKBOX = (
    '{namespace="monitoring",'
    'pod=~"mlops-blackbox-exporter-.*",'
    'container="blackbox-exporter"}'
)

POSTGRES = (
    '{namespace="mlops",service="postgres-exporter"}'
)

MINIO = (
    '{namespace="mlops",service="minio-metrics",'
    'metrics_scope="cluster"}'
)

MEMORY_LABELS = (
    'namespace="mlops",pod=~"mlflow-.*",'
    'container="mlflow",resource="memory",unit="byte"'
)

CPU_LABELS = (
    'namespace="mlops",pod=~"mlflow-.*",'
    'container="mlflow",resource="cpu",unit="core"'
)


def probe(name):
    return name + JOB


def deployment(name):
    return f"max({name}{DEPLOYMENT})"


def by_container(expression):
    return (
        "max by (namespace, pod, container) "
        f"({expression})"
    )


# ============================================================
# 2. Expressions calculees
# ============================================================

cpu = (
    "1000 * sum(rate("
    f"container_cpu_usage_seconds_total{CONTAINER}[5m]"
    "))"
)

cpu_request = (
    "1000 * "
    "sum("
    "kube_pod_container_resource_requests"
    f"{{{CPU_LABELS}}}"
    ")"
)

memory = by_container(
    f"container_memory_working_set_bytes{CONTAINER}"
)

rss = by_container(
    f"container_memory_rss{CONTAINER}"
)

memory_request = by_container(
    "kube_pod_container_resource_requests"
    f"{{{MEMORY_LABELS}}}"
)

memory_limit = by_container(
    "kube_pod_container_resource_limits"
    f"{{{MEMORY_LABELS}}}"
)

memory_percent = (
    f"100 * ({memory}) / ({memory_limit})"
)

memory_remaining = (
    f"({memory_limit}) - ({memory})"
)

desired = deployment(
    "kube_deployment_spec_replicas"
)

available = deployment(
    "kube_deployment_status_replicas_available"
)

ready = deployment(
    "kube_deployment_status_replicas_ready"
)

unavailable = deployment(
    "kube_deployment_status_replicas_unavailable"
)

replica_percent = (
    f"100 * ({available}) / ({desired} > 0)"
)

restarts = (
    f"sum(kube_pod_container_status_restarts_total{CONTAINER})"
)

new_restarts = (
    "sum(increase("
    f"kube_pod_container_status_restarts_total{CONTAINER}[1h]"
    "))"
)

last_reason = (
    f"kube_pod_container_status_last_terminated_reason{CONTAINER}"
    " == 1"
)

last_termination = (
    "1000 * "
    "kube_pod_container_status_last_terminated_timestamp"
    f"{CONTAINER}"
)

bb_cpu = (
    "1000 * sum(rate("
    f"container_cpu_usage_seconds_total{BLACKBOX}[5m]"
    "))"
)

bb_memory = (
    f"sum(container_memory_working_set_bytes{BLACKBOX})"
)

bb_restarts = (
    f"sum(kube_pod_container_status_restarts_total{BLACKBOX})"
)

probe_success_rate = (
    f"100 * avg_over_time(probe_success{JOB}[5m])"
)

probe_count = (
    f"count_over_time(probe_success{JOB}[5m])"
)

scrape_success_rate = (
    f"100 * avg_over_time(up{JOB}[5m])"
)

postgres_health = f"min(pg_up{POSTGRES})"

minio_health = (
    f"min(minio_cluster_health_status{MINIO})"
)

# ============================================================
# 3. Couleurs et seuils
# ============================================================

HEALTH = [(None, "red"), (1, "green")]

ERRORS = [(None, "green"), (1, "red")]

PERCENT = [
    (None, "green"),
    (80, "orange"),
    (90, "red")
]

SUCCESS_RATE = [
    (None, "red"),
    (95, "orange"),
    (100, "green")
]

LATENCY = [
    (None, "green"),
    (500, "orange"),
    (2000, "red")
]

HTTP_STATUS = [
    (None, "red"),
    (200, "green"),
    (201, "red")
]

UP_DOWN = [{
    "type": "value",
    "options": {
        "0": {"text": "DOWN", "color": "red"},
        "1": {"text": "UP", "color": "green"}
    }
}]

# ============================================================
# 4. Construction generique des panneaux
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
        "gridPos": {
            "x": 0, "y": y, "w": 24, "h": 1
        },
        "panels": []
    })

    y += 1


def panel(
    title,
    queries,
    kind="stat",
    unit="short",
    thresholds=None,
    mappings=None,
    decimals=None,
    minimum=None,
    maximum=None,
    soft_max=None,
    description="",
    text_mode="auto"
):

    if isinstance(queries, str):
        queries = [(queries, title)]

    defaults = {
        "unit": unit,
        "noValue": "N/A",
        "color": {
            "mode": "palette-classic"
            if kind == "timeseries" else "fixed"
        },
        "mappings": mappings or []
    }

    if kind != "timeseries":
        defaults["color"]["fixedColor"] = "blue"

    if thresholds:
        defaults["color"] = {"mode": "thresholds"}
        defaults["thresholds"] = {
            "mode": "absolute",
            "steps": [
                {"value": value, "color": color}
                for value, color in thresholds
            ]
        }

    if minimum is not None:
        defaults["min"] = minimum

    if maximum is not None:
        defaults["max"] = maximum

    if decimals is not None:
        defaults["decimals"] = decimals

    if kind == "timeseries":

        defaults["custom"] = {
            "drawStyle": "line",
            "lineWidth": 2,
            "fillOpacity": 8,
            "showPoints": "never",
            "spanNulls": False,
            "axisPlacement": "auto",
            "scaleDistribution": {"type": "linear"}
        }

        if soft_max is not None:
            defaults["custom"]["axisSoftMax"] = soft_max

        options = {
            "legend": {
                "displayMode": "table",
                "placement": "bottom",
                "showLegend": True,
                "calcs": ["lastNotNull", "max"]
            },
            "tooltip": {
                "mode": "multi",
                "sort": "desc"
            }
        }

    else:

        options = {
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": False
            },
            "orientation": "auto"
        }

        if kind == "stat":
            options.update({
                "colorMode": "value",
                "graphMode": "none",
                "textMode": text_mode,
                "justifyMode": "auto"
            })

        elif kind == "gauge":
            options.update({
                "showThresholdLabels": False,
                "showThresholdMarkers": True
            })

    targets = []

    for i, (expression, legend) in enumerate(queries):

        targets.append({
            "refId": chr(ord("A") + i),
            "datasource": DS,
            "expr": expression,
            "legendFormat": legend,
            "instant": kind != "timeseries",
            "range": kind == "timeseries",
            "format": "time_series"
        })

    return {
        "type": kind,
        "title": title,
        "description": description,
        "datasource": DS,
        "fieldConfig": {
            "defaults": defaults,
            "overrides": []
        },
        "options": options,
        "targets": targets
    }


def line(*items, height=5):

    global y

    width = 24 // len(items)

    for i, item in enumerate(items):

        item["id"] = len(panels) + 1

        item["gridPos"] = {
            "x": i * width,
            "y": y,
            "w": width,
            "h": height
        }

        panels.append(item)

    y += height


def stat(title, query, **kwargs):

    return panel(title, query, **kwargs)


def graph(title, queries, **kwargs):

    return panel(
        title,
        queries,
        kind="timeseries",
        **kwargs
    )


# ============================================================
# 5. Disponibilite generale
# ============================================================

row("01 - Disponibilite generale")

line(
    stat(
        "Sonde MLflow",
        probe("probe_success"),
        thresholds=HEALTH,
        mappings=UP_DOWN,
        description="Verification HTTP de /health."
    ),
    stat(
        "Code HTTP",
        probe("probe_http_status_code"),
        thresholds=HTTP_STATUS,
        decimals=0
    ),
    stat(
        "Collecte Prometheus",
        probe("up"),
        thresholds=HEALTH,
        mappings=UP_DOWN
    ),
    stat(
        "Repliques disponibles",
        replica_percent,
        unit="percent",
        thresholds=SUCCESS_RATE,
        decimals=0
    )
)

line(
    graph(
        "Disponibilite de MLflow et de la collecte",
        [
            (probe("probe_success"), "Sonde MLflow"),
            (probe("up"), "Collecte Prometheus")
        ],
        minimum=0,
        maximum=1,
        decimals=0
    ),
    graph(
        "Etat des repliques",
        [
            (desired, "Souhaitees"),
            (available, "Disponibles"),
            (ready, "Ready"),
            (unavailable, "Indisponibles")
        ],
        minimum=0,
        soft_max=1,
        decimals=0
    ),
    height=8
)

# ============================================================
# 6. Performance HTTP
# ============================================================

row("02 - Performance HTTP")

line(
    stat(
        "Latence actuelle",
        f"1000 * {probe('probe_duration_seconds')}",
        unit="ms",
        thresholds=LATENCY,
        decimals=2
    ),
    stat(
        "Timeout de la sonde",
        probe("probe_timeout_seconds"),
        unit="s"
    ),
    stat(
        "Succes des sondes sur 5 min",
        probe_success_rate,
        unit="percent",
        thresholds=SUCCESS_RATE,
        decimals=1,
        description=(
            "Proportion de sondes reussies parmi "
            "les sondes effectivement collectees."
        )
    )
)

line(
    graph(
        "Evolution de la latence HTTP",
        [
            (
                f"1000 * {probe('probe_duration_seconds')}",
                "Latence totale"
            ),
            (
                f"1000 * avg_over_time(probe_duration_seconds{JOB}[5m])",
                "Moyenne 5 min"
            ),
            (
                f"1000 * quantile_over_time(0.95, probe_duration_seconds{JOB}[30m])",
                "P95 des sondes sur 30 min"
            )
        ],
        unit="ms",
        minimum=0,
        description=(
            "Latence de /health uniquement. "
            "Le P95 est indicatif avec peu de sondes."
        )
    ),
    graph(
        "Duree HTTP par phase",
        [(
            f"1000 * {probe('probe_http_duration_seconds')}",
            "{{phase}}"
        )],
        unit="ms",
        minimum=0
    ),
    height=9
)

line(
    graph(
        "Temps de resolution DNS",
        f"1000 * {probe('probe_dns_lookup_time_seconds')}",
        unit="ms",
        minimum=0
    ),
    graph(
        "Taux de succes des sondes sur 5 min",
        probe_success_rate,
        unit="percent",
        minimum=0,
        maximum=100
    ),
    height=8
)

# ============================================================
# 7. Ressources MLflow
# ============================================================

row("03 - Ressources MLflow")

line(
    stat(
        "CPU MLflow",
        cpu,
        unit="suffix:mCPU",
        decimals=2
    ),
    stat(
        "RAM working set",
        memory,
        unit="bytes"
    ),
    panel(
        "Utilisation limite memoire",
        memory_percent,
        kind="gauge",
        unit="percent",
        thresholds=PERCENT,
        minimum=0,
        maximum=100,
        decimals=2
    ),
    stat(
        "Marge memoire restante",
        memory_remaining,
        unit="bytes"
    ),
    height=6
)

line(
    stat(
        "Request memoire",
        memory_request,
        unit="bytes"
    ),
    stat(
        "Limite memoire",
        memory_limit,
        unit="bytes"
    ),
    stat(
        "Request CPU",
        cpu_request,
        unit="suffix:mCPU"
    )
)

line(
    graph(
        "Evolution CPU MLflow",
        [
            (cpu, "Consommation CPU"),
            (cpu_request, "Request CPU")
        ],
        unit="suffix:mCPU",
        minimum=0
    ),
    graph(
        "Evolution memoire MLflow",
        [
            (memory, "Working set - {{pod}}"),
            (rss, "RSS - {{pod}}"),
            (memory_request, "Request - {{pod}}"),
            (memory_limit, "Limite - {{pod}}")
        ],
        unit="bytes",
        minimum=0
    ),
    height=9
)

line(
    graph(
        "Pourcentage de la limite memoire utilisee",
        [(memory_percent, "{{pod}}")],
        unit="percent",
        minimum=0,
        soft_max=100
    ),
    height=8
)

# ============================================================
# 8. Stabilite Kubernetes
# ============================================================

row("04 - Stabilite Kubernetes")

line(
    stat(
        "Repliques souhaitees",
        desired,
        decimals=0
    ),
    stat(
        "Repliques disponibles",
        available,
        decimals=0
    ),
    stat(
        "Repliques Ready",
        ready,
        decimals=0
    ),
    stat(
        "Repliques indisponibles",
        unavailable,
        thresholds=ERRORS,
        decimals=0
    )
)

line(
    stat(
        "Redemarrages des pods actuels",
        restarts,
        decimals=0
    ),
    stat(
        "Nouveaux redemarrages sur 1h",
        new_restarts,
        thresholds=ERRORS,
        decimals=1
    ),
    stat(
        "Derniere raison de terminaison",
        [(last_reason, "{{reason}}")],
        text_mode="name",
        description=(
            "Derniere raison connue uniquement. "
            "Ne constitue pas un historique OOMKilled."
        )
    )
)

line(
    stat(
        "Date derniere terminaison",
        [(last_termination, "{{pod}}")],
        unit="dateTimeAsIso"
    )
)

line(
    graph(
        "Evolution des redemarrages",
        restarts,
        minimum=0,
        decimals=0
    ),
    graph(
        "Nouveaux redemarrages sur 1h",
        new_restarts,
        minimum=0,
        soft_max=1
    ),
    height=8
)

# ============================================================
# 9. Sante des dependances
# ============================================================

row("05 - Sante des dependances")

line(
    stat(
        "PostgreSQL",
        postgres_health,
        thresholds=HEALTH,
        mappings=UP_DOWN
    ),
    stat(
        "MinIO",
        minio_health,
        thresholds=HEALTH,
        mappings=UP_DOWN
    )
)

line(
    graph(
        "Disponibilite PostgreSQL et MinIO",
        [
            (postgres_health, "PostgreSQL"),
            (minio_health, "MinIO")
        ],
        minimum=0,
        maximum=1,
        decimals=0,
        description=(
            "Sante des dependances observee separement. "
            "Ne valide pas les transactions MLflow."
        )
    ),
    height=8
)

# ============================================================
# 10. Ressources Blackbox Exporter
# ============================================================

row("06 - Ressources Blackbox Exporter")

line(
    stat(
        "CPU Blackbox",
        bb_cpu,
        unit="suffix:mCPU",
        decimals=2
    ),
    stat(
        "RAM Blackbox",
        bb_memory,
        unit="bytes"
    ),
    stat(
        "Redemarrages Blackbox",
        bb_restarts,
        decimals=0
    )
)

line(
    graph(
        "Evolution CPU Blackbox",
        bb_cpu,
        unit="suffix:mCPU",
        minimum=0
    ),
    graph(
        "Evolution RAM Blackbox",
        bb_memory,
        unit="bytes",
        minimum=0
    ),
    height=8
)

# ============================================================
# 11. Qualite de la supervision
# ============================================================

row("07 - Qualite de la supervision")

line(
    stat(
        "Echantillons par collecte",
        probe("scrape_samples_scraped"),
        decimals=0
    ),
    stat(
        "Nombre de sondes sur 5 min",
        probe_count,
        decimals=0
    ),
    stat(
        "Duree de collecte Prometheus",
        f"1000 * {probe('scrape_duration_seconds')}",
        unit="ms",
        decimals=2
    )
)

line(
    graph(
        "Duree de collecte et de sonde",
        [
            (
                f"1000 * {probe('scrape_duration_seconds')}",
                "Collecte Prometheus"
            ),
            (
                f"1000 * {probe('probe_duration_seconds')}",
                "Sonde Blackbox"
            )
        ],
        unit="ms",
        minimum=0
    ),
    graph(
        "Succes de la collecte et des sondes",
        [
            (scrape_success_rate, "Collecte"),
            (probe_success_rate, "Sonde")
        ],
        unit="percent",
        minimum=0,
        maximum=100
    ),
    height=8
)

line(
    graph(
        "Volume des echantillons collectes",
        probe("scrape_samples_scraped"),
        minimum=0,
        decimals=0
    ),
    graph(
        "Nombre de sondes collectees sur 5 min",
        probe_count,
        minimum=0,
        decimals=0
    ),
    height=8
)

# ============================================================
# 12. Journaux - future integration Loki
# ============================================================

row("08 - Journaux MLflow")

line(
    {
        "type": "text",
        "title": "Collecte centralisee des journaux",
        "options": {
            "mode": "markdown",
            "content": (
                "### Integration Loki et Alloy a venir\n\n"
                "Les journaux MLflow seront integres "
                "lors de la centralisation des logs MLOps.\n\n"
                "Les metriques HTTP actuelles concernent "
                "uniquement la sonde /health."
            )
        }
    },
    height=4
)

# ============================================================
# 13. Generation JSON
# ============================================================

dashboard = {
    "id": None,
    "uid": "mlops-mlflow",
    "title": "MLOps - MLflow Monitoring",
    "description": (
        "Supervision HTTP de MLflow, ressources Kubernetes, "
        "stabilite, dependances et Blackbox Exporter."
    ),
    "tags": [
        "mlops", "mlflow", "observability", "kubernetes"
    ],
    "timezone": "Europe/Paris",
    "schemaVersion": 39,
    "version": 1,
    "editable": False,
    "refresh": "1m",
    "time": {
        "from": "now-6h",
        "to": "now"
    },
    "timepicker": {},
    "templating": {"list": []},
    "annotations": {"list": []},
    "panels": panels
}

OUTPUT.parent.mkdir(
    parents=True,
    exist_ok=True
)

OUTPUT.write_text(
    json.dumps(
        dashboard,
        indent=2,
        ensure_ascii=False
    ) + "\n",
    encoding="utf-8"
)

print("Dashboard genere :", OUTPUT)
print("UID :", dashboard["uid"])
print("Datasource :", args.datasource_uid)
print("Nombre total de panneaux :", len(panels))

print(
    "Nombre de sections :",
    sum(p["type"] == "row" for p in panels)
)

print(
    "Nombre de requetes PromQL :",
    sum(len(p.get("targets", [])) for p in panels)
)
