
#!/usr/bin/env python3
"""
Dashboard as Code - MLOps MinIO Monitoring.

Sources :
- Metriques natives MinIO v2.
- Metriques Kubernetes.
- Metriques de collecte Prometheus.

Aucune modification de MinIO ou du cluster.
"""

import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--datasource-uid", default="prometheus")
args = parser.parse_args()

BASE_DIR = Path(__file__).resolve().parent.parent

OUTPUT = BASE_DIR / "dashboards" / "minio.json"

DS = {
    "type": "prometheus",
    "uid": args.datasource_uid
}

# ============================================================
# 1. Selecteurs PromQL
# ============================================================

MINIO = 'namespace="mlops",service="minio-metrics"'

CONTAINER = (
    '{namespace="mlops",pod="minio-0",container="minio"}'
)

PVC = (
    '{namespace="mlops",'
    'persistentvolumeclaim="data-minio-0"}'
)

POD = '{namespace="mlops",pod="minio-0"}'


def metric(name, scope=None):
    labels = MINIO

    if scope:
        labels += f',metrics_scope="{scope}"'

    return f"{name}{{{labels}}}"


def cluster(name):
    return metric(name, "cluster")


def node(name):
    return metric(name, "node")


def bucket(name):
    return metric(name, "bucket")


def resource(name):
    return metric(name, "resource")


# ============================================================
# 2. Configuration des couleurs
# ============================================================

HEALTH = [(None, "red"), (1, "green")]

ERRORS = [(None, "green"), (1, "red")]

PERCENT = [
    (None, "green"),
    (70, "orange"),
    (90, "red")
]

AVAILABLE = [
    (None, "red"),
    (3, "orange"),
    (4, "green")
]


# ============================================================
# 3. Fonctions de construction des panneaux
# ============================================================

panels = []

next_id = 1
y = 0


def add_row(title):
    global next_id, y

    panels.append({
        "id": next_id,
        "type": "row",
        "title": title,
        "collapsed": False,
        "gridPos": {
            "x": 0, "y": y, "w": 24, "h": 1
        },
        "panels": []
    })

    next_id += 1
    y += 1


def add_panel(
    title,
    queries,
    x,
    width,
    height=5,
    kind="stat",
    unit="short",
    thresholds=None,
    minimum=None,
    maximum=None,
    mappings=None,
    decimals=None,
    description=""
):
    global next_id

    # Chaque requete : (expression, legende).
    if isinstance(queries, str):
        queries = [(queries, "")]

    defaults = {
        "unit": unit,
        "noValue": "N/A",
        "color": {
            "mode": (
                "palette-classic"
                if kind == "timeseries"
                else "fixed"
            )
        },
        "mappings": mappings or []
    }

    if kind != "timeseries":
        defaults["color"]["fixedColor"] = "blue"

    if thresholds:
        defaults["color"] = {
            "mode": "thresholds"
        }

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
            "scaleDistribution": {
                "type": "linear"
            }
        }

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
                "textMode": "auto",
                "justifyMode": "auto"
            })

        elif kind == "gauge":
            options.update({
                "showThresholdLabels": False,
                "showThresholdMarkers": True
            })

    targets = []

    for index, (expression, legend) in enumerate(queries):
        targets.append({
            "refId": chr(ord("A") + index),
            "datasource": DS,
            "expr": expression,
            "legendFormat": legend,
            "instant": kind != "timeseries",
            "range": kind == "timeseries",
            "format": "time_series"
        })

    panels.append({
        "id": next_id,
        "type": kind,
        "title": title,
        "description": description,
        "datasource": DS,
        "gridPos": {
            "x": x,
            "y": y,
            "w": width,
            "h": height
        },
        "fieldConfig": {
            "defaults": defaults,
            "overrides": []
        },
        "options": options,
        "targets": targets
    })

    next_id += 1


def next_line(height):
    global y
    y += height


# ============================================================
# 4. Disponibilite generale
# ============================================================

add_row("01 - Disponibilite generale")

add_panel(
    "Sante MinIO",
    f"min({cluster('minio_cluster_health_status')})",
    0, 6,
    thresholds=HEALTH,
    mappings=[{
        "type": "value",
        "options": {
            "0": {"text": "DOWN", "color": "red"},
            "1": {"text": "UP", "color": "green"}
        }
    }],
    description="Etat de sante rapporte par MinIO."
)

add_panel(
    "Endpoints UP (sur 4)",
    f"sum({metric('up')}) or vector(0)",
    6, 6,
    thresholds=AVAILABLE,
    decimals=0
)

add_panel(
    "Uptime MinIO",
    cluster("minio_node_process_uptime_seconds"),
    12, 6,
    unit="s"
)

add_panel(
    "Noeuds MinIO offline",
    cluster("minio_cluster_nodes_offline_total"),
    18, 6,
    thresholds=ERRORS,
    decimals=0
)

next_line(5)


# ============================================================
# 5. Capacite de stockage
# ============================================================

add_row("02 - Capacite de stockage")

total = cluster(
    "minio_cluster_capacity_usable_total_bytes"
)

free = cluster(
    "minio_cluster_capacity_usable_free_bytes"
)

used = f"({total} - {free})"

usage = f"(100 * (1 - {free} / {total}))"

add_panel(
    "Utilisation du stockage",
    usage,
    0, 6,
    height=6,
    kind="gauge",
    unit="percent",
    minimum=0,
    maximum=100,
    thresholds=PERCENT,
    decimals=2
)

add_panel(
    "Capacite utilisable",
    total,
    6, 6,
    height=6,
    unit="bytes"
)

add_panel(
    "Espace libre",
    free,
    12, 6,
    height=6,
    unit="bytes"
)

add_panel(
    "Espace disque utilise",
    used,
    18, 6,
    height=6,
    unit="bytes"
)

next_line(6)

add_panel(
    "Evolution de l'espace disque",
    [(used, "Utilise"), (free, "Libre")],
    0, 12,
    height=8,
    kind="timeseries",
    unit="bytes",
    minimum=0
)

add_panel(
    "Evolution du taux d'utilisation",
    usage,
    12, 12,
    height=8,
    kind="timeseries",
    unit="percent",
    minimum=0,
    maximum=100
)

next_line(8)


# ============================================================
# 6. Buckets et objets
# ============================================================

add_row("03 - Buckets et objets")

add_panel(
    "Nombre de buckets",
    cluster("minio_cluster_bucket_total"),
    0, 8,
    decimals=0
)

add_panel(
    "Nombre total d'objets",
    cluster("minio_cluster_usage_object_total"),
    8, 8,
    decimals=0
)

add_panel(
    "Volume total des objets",
    cluster("minio_cluster_usage_total_bytes"),
    16, 8,
    unit="bytes"
)

next_line(5)

add_panel(
    "Taille des buckets",
    [(
        bucket("minio_bucket_usage_total_bytes"),
        "{{bucket}}"
    )],
    0, 12,
    height=8,
    kind="timeseries",
    unit="bytes",
    minimum=0
)

add_panel(
    "Nombre d'objets par bucket",
    [(
        bucket("minio_bucket_usage_object_total"),
        "{{bucket}}"
    )],
    12, 12,
    height=8,
    kind="timeseries",
    minimum=0,
    decimals=0
)

next_line(8)


# ============================================================
# 7. Sante et performance des disques
# ============================================================

add_row("04 - Sante et performance des disques")

add_panel(
    "Disques online",
    cluster("minio_cluster_drive_online_total"),
    0, 6,
    thresholds=HEALTH,
    decimals=0
)

add_panel(
    "Disques offline",
    cluster("minio_cluster_drive_offline_total"),
    6, 6,
    thresholds=ERRORS,
    decimals=0
)

add_panel(
    "Erreurs I/O cumulees",
    node("minio_node_drive_errors_ioerror"),
    12, 6,
    thresholds=ERRORS,
    decimals=0
)

add_panel(
    "Timeouts disque cumules",
    node("minio_node_drive_errors_timeout"),
    18, 6,
    thresholds=ERRORS,
    decimals=0
)

next_line(5)

add_panel(
    "Latence moyenne des operations disque",
    [(
        f"{node('minio_node_drive_latency_us')} / 1000",
        "{{api}} - {{drive}}"
    )],
    0, 12,
    height=9,
    kind="timeseries",
    unit="ms",
    minimum=0,
    description=(
        "Latence moyenne des operations internes "
        "de stockage, convertie de microsecondes "
        "en millisecondes. Ce n'est pas la latence S3."
    )
)

add_panel(
    "Occupation du disque",
    [(
        resource("minio_node_drive_perc_util"),
        "{{drive}}"
    )],
    12, 12,
    height=9,
    kind="timeseries",
    unit="percent",
    minimum=0,
    maximum=100
)

next_line(9)

add_panel(
    "Nouvelles erreurs disque sur 5 min",
    [
        (
            f"increase({node('minio_node_drive_errors_ioerror')}[5m])",
            "I/O"
        ),
        (
            f"increase({node('minio_node_drive_errors_timeout')}[5m])",
            "Timeout"
        )
    ],
    0, 12,
    height=8,
    kind="timeseries",
    minimum=0
)

add_panel(
    "Debit disque",
    [
        (
            resource("minio_node_drive_reads_kb_per_sec"),
            "Lecture"
        ),
        (
            resource("minio_node_drive_writes_kb_per_sec"),
            "Ecriture"
        )
    ],
    12, 12,
    height=8,
    kind="timeseries",
    unit="suffix:KB/s",
    minimum=0
)

next_line(8)


# ============================================================
# 8. Activite S3 et reseau
# ============================================================

add_row("05 - Activite S3 et reseau")

add_panel(
    "Requetes entrantes",
    cluster("minio_s3_requests_incoming_total"),
    0, 6,
    decimals=0
)

add_panel(
    "Requetes en attente",
    cluster("minio_s3_requests_waiting_total"),
    6, 6,
    decimals=0
)

add_panel(
    "Rejets authentification sur 5 min",
    f"increase({cluster('minio_s3_requests_rejected_auth_total')}[5m])",
    12, 6,
    thresholds=ERRORS,
    decimals=1
)

add_panel(
    "Trafic S3 total depuis demarrage",
    (
        f"{cluster('minio_s3_traffic_received_bytes')}"
        f" + {cluster('minio_s3_traffic_sent_bytes')}"
    ),
    18, 6,
    unit="bytes"
)

next_line(5)

add_panel(
    "Activite des requetes S3",
    [
        (
            cluster("minio_s3_requests_incoming_total"),
            "Entrantes"
        ),
        (
            cluster("minio_s3_requests_waiting_total"),
            "En attente"
        )
    ],
    0, 12,
    height=8,
    kind="timeseries",
    minimum=0
)

add_panel(
    "Rejets S3 sur 5 min",
    [
        (
            f"increase({cluster(name)}[5m])",
            legend
        )
        for name, legend in [
            ("minio_s3_requests_rejected_auth_total", "Auth"),
            ("minio_s3_requests_rejected_header_total", "Header"),
            ("minio_s3_requests_rejected_invalid_total", "Invalid"),
            ("minio_s3_requests_rejected_timestamp_total", "Timestamp")
        ]
    ],
    12, 12,
    height=8,
    kind="timeseries",
    minimum=0
)

next_line(8)

add_panel(
    "Debit du trafic S3",
    [
        (
            f"rate({cluster('minio_s3_traffic_received_bytes')}[5m])",
            "Entrant"
        ),
        (
            f"rate({cluster('minio_s3_traffic_sent_bytes')}[5m])",
            "Sortant"
        )
    ],
    0, 24,
    height=8,
    kind="timeseries",
    unit="Bps",
    minimum=0
)

next_line(8)


# ============================================================
# 9. Ressources et Kubernetes
# ============================================================

add_row("06 - Ressources et Kubernetes")

cpu = (
    "1000 * sum(rate("
    f"container_cpu_usage_seconds_total{CONTAINER}[5m]"
    "))"
)

memory = (
    f"sum(container_memory_working_set_bytes{CONTAINER})"
)

pvc_usage = (
    "100 * "
    f"max(kubelet_volume_stats_used_bytes{PVC})"
    " / "
    f"max(kubelet_volume_stats_capacity_bytes{PVC})"
)

restarts = (
    "sum("
    f"kube_pod_container_status_restarts_total{POD}"
    ")"
)

add_panel(
    "CPU conteneur MinIO",
    cpu,
    0, 6,
    unit="suffix:mCPU",
    decimals=1
)

add_panel(
    "RAM conteneur MinIO",
    memory,
    6, 6,
    unit="bytes"
)

add_panel(
    "Utilisation PVC MinIO",
    pvc_usage,
    12, 6,
    kind="gauge",
    unit="percent",
    thresholds=PERCENT,
    minimum=0,
    maximum=100,
    decimals=2
)

add_panel(
    "Redemarrages du pod",
    restarts,
    18, 6,
    decimals=0
)

next_line(5)

add_panel(
    "Evolution CPU MinIO",
    [
        (cpu, "Conteneur"),
        (
            "1000 * rate("
            f"{cluster('minio_node_process_cpu_total_seconds')}[5m]"
            ")",
            "Processus MinIO"
        )
    ],
    0, 12,
    height=8,
    kind="timeseries",
    unit="suffix:mCPU",
    minimum=0
)

add_panel(
    "Evolution RAM MinIO",
    [
        (memory, "Working set Kubernetes"),
        (
            cluster("minio_node_process_resident_memory_bytes"),
            "RSS processus"
        )
    ],
    12, 12,
    height=8,
    kind="timeseries",
    unit="bytes",
    minimum=0
)

next_line(8)


# ============================================================
# 10. Qualite de la supervision
# ============================================================

add_row("07 - Qualite de la supervision")

add_panel(
    "Disponibilite par endpoint",
    [(metric("up"), "{{metrics_scope}}")],
    0, 12,
    height=8,
    kind="timeseries",
    minimum=0,
    maximum=1,
    decimals=0
)

add_panel(
    "Duree de collecte",
    [(
        f"1000 * {metric('scrape_duration_seconds')}",
        "{{metrics_scope}}"
    )],
    12, 12,
    height=8,
    kind="timeseries",
    unit="ms",
    minimum=0
)

next_line(8)

add_panel(
    "Echantillons collectes par endpoint",
    [(
        metric("scrape_samples_scraped"),
        "{{metrics_scope}}"
    )],
    0, 12,
    height=8,
    kind="timeseries",
    minimum=0,
    decimals=0
)

add_panel(
    "Total des echantillons collectes",
    f"sum({metric('scrape_samples_scraped')})",
    12, 12,
    height=8,
    kind="timeseries",
    minimum=0,
    decimals=0
)

next_line(8)


# ============================================================
# 11. Journaux - future integration Loki
# ============================================================

add_row("08 - Journaux MinIO")

panels.append({
    "id": next_id,
    "type": "text",
    "title": "Collecte centralisee des journaux",
    "gridPos": {
        "x": 0,
        "y": y,
        "w": 24,
        "h": 4
    },
    "options": {
        "mode": "markdown",
        "content": (
            "### Integration Loki et Alloy a venir\n"
            "Cette section sera completee lors de "
            "la centralisation des journaux MLOps.\n\n"
            "Aucune source Loki n'est configuree "
            "dans ce dashboard pour le moment."
        )
    }
})


# ============================================================
# 12. Generation du dashboard JSON
# ============================================================

dashboard = {
    "id": None,
    "uid": "mlops-minio",
    "title": "MLOps - MinIO Monitoring",
    "description": (
        "Supervision native MinIO : disponibilite, "
        "stockage, buckets, activite S3, ressources "
        "Kubernetes et qualite de collecte."
    ),
    "tags": [
        "mlops",
        "minio",
        "observability",
        "kubernetes"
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
