
#!/usr/bin/env python3

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

parser = argparse.ArgumentParser()
parser.add_argument("--datasource-uid", default="prometheus")
args = parser.parse_args()

DS = {
    "type": "prometheus",
    "uid": args.datasource_uid
}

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


def panel(title, expr, x=0, w=12, h=7,
          unit="short", legend="{{instance}}",
          kind="timeseries", description=""):

    defaults = {
        "unit": unit,
        "decimals": 2,
        "noValue": "N/D"
    }

    options = {}

    if kind == "timeseries":

        defaults["min"] = 0

        if unit == "percent":
            defaults["max"] = 100

        defaults["color"] = {
            "mode": "palette-classic"
        }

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
            "interval": "60s",
            "instant": kind == "table",
            "range": kind == "timeseries",
            "format": (
                "table" if kind == "table"
                else "time_series"
            )
        }]
    })


def next_line(height=7):
    global y
    y += height


NODE = '{job="node-exporter"}'

DISK = '{job="node-exporter",device="vda"}'

API = '{job="apiserver"}'


# ==========================================
# 1. CONTENTION CPU
# ==========================================

row("1. Contention CPU des machines virtuelles")

panel(
    "CPU steal par noeud",
    '100 * avg by(instance) ('
    'rate(node_cpu_seconds_total'
    '{job="node-exporter",mode="steal"}[5m]))',
    x=0,
    unit="percent",
    description="Temps CPU indisponible au niveau hyperviseur."
)

panel(
    "Pression CPU PSI",
    "100 * rate(node_pressure_cpu_waiting_seconds_total"
    + NODE + "[5m])",
    x=12,
    unit="percent"
)

next_line()

panel(
    "Load average 1 minute",
    "node_load1" + NODE,
    x=0
)

panel(
    "Load average 5 minutes",
    "node_load5" + NODE,
    x=12
)

next_line()


# ==========================================
# 2. MEMOIRE ET STOCKAGE
# ==========================================

row("2. Pression memoire et stockage")

panel(
    "RAM disponible",
    "node_memory_MemAvailable_bytes" + NODE,
    x=0,
    unit="bytes"
)

panel(
    "Pression memoire PSI",
    "100 * rate(node_pressure_memory_waiting_seconds_total"
    + NODE + "[5m])",
    x=12,
    unit="percent"
)

next_line()

panel(
    "Pression IO PSI some",
    "100 * rate(node_pressure_io_waiting_seconds_total"
    + NODE + "[5m])",
    x=0,
    unit="percent"
)

panel(
    "Pression IO PSI full",
    "100 * rate(node_pressure_io_stalled_seconds_total"
    + NODE + "[5m])",
    x=12,
    unit="percent"
)

next_line()

panel(
    "Occupation du filesystem racine",
    '100 * (1 - node_filesystem_avail_bytes'
    '{job="node-exporter",mountpoint="/"} / '
    'node_filesystem_size_bytes'
    '{job="node-exporter",mountpoint="/"})',
    x=0,
    unit="percent"
)

panel(
    "Activite disque principal vda",
    "100 * rate(node_disk_io_time_seconds_total"
    + DISK + "[5m])",
    x=12,
    unit="percent"
)

next_line()

for x, operation, counter, duration in [
    (
        0, "lecture",
        "node_disk_reads_completed_total",
        "node_disk_read_time_seconds_total"
    ),
    (
        12, "ecriture",
        "node_disk_writes_completed_total",
        "node_disk_write_time_seconds_total"
    )
]:

    expression = (
        "1000 * rate(" + duration + DISK + "[5m])"
        " / (rate(" + counter + DISK + "[5m]) > 0)"
    )

    panel(
        "Latence moyenne " + operation + " vda",
        expression,
        x=x,
        unit="ms",
        description="N/D en absence d'operations."
    )

next_line()


# ==========================================
# 3. API KUBERNETES
# ==========================================

row("3. Disponibilite et performances API Kubernetes")

panel(
    "Collectes API reussies sur 1h",
    "100 * avg_over_time(up" + API + "[1h])",
    x=0,
    unit="percent",
    description="Succes de collecte, pas disponibilite continue."
)

panel(
    "Duree des scrapes API",
    "scrape_duration_seconds" + API,
    x=12,
    unit="s"
)

next_line()

api_bucket = (
    'apiserver_request_duration_seconds_bucket'
    '{job="apiserver",'
    'verb=~"GET|LIST|POST|PUT|PATCH|DELETE"}'
)

api_observations = (
    'apiserver_request_duration_seconds_bucket'
    '{job="apiserver",le="+Inf",'
    'verb=~"GET|LIST|POST|PUT|PATCH|DELETE"}'
)

api_p99 = (
    "histogram_quantile(0.99, "
    "sum by(verb,le) (rate("
    + api_bucket + "[5m])))"
    " and on(verb) "
    "(sum by(verb) (rate("
    + api_observations + "[5m])) > 0)"
)

panel(
    "Latence API P99 par verbe",
    api_p99,
    w=24,
    unit="s",
    legend="{{verb}}",
    description="Estimation par histogramme sur 5 minutes."
)

next_line()

panel(
    "Requetes API par code HTTP",
    "sum by(code) (rate(apiserver_request_total"
    + API + "[5m]))",
    x=0,
    unit="reqps",
    legend="{{code}}"
)

panel(
    "Proportion erreurs API HTTP 5xx",
    '100 * (sum(rate(apiserver_request_total'
    '{job="apiserver",code=~"5.."}[5m])) '
    'or vector(0)) / '
    '(sum(rate(apiserver_request_total'
    '{job="apiserver"}[5m])) > 0)',
    x=12,
    unit="percent",
    legend="HTTP 5xx"
)

next_line()


# ==========================================
# 4. REQUETES VERS ETCD
# ==========================================

row("4. Requetes vers etcd - vue API server")

etcd_p99 = (
    "histogram_quantile(0.99,"
    "sum by(instance,le) (rate("
    "etcd_request_duration_seconds_bucket"
    + API + "[5m])))"
    " and on(instance) "
    "(sum by(instance) (rate("
    'etcd_request_duration_seconds_bucket'
    '{job="apiserver",le="+Inf"}[5m])) > 0)'
)

panel(
    "Latence P99 des requetes vers etcd",
    etcd_p99,
    x=0,
    unit="s"
)

panel(
    "Requetes vers etcd par seconde",
    "sum by(instance) (rate(etcd_requests_total"
    + API + "[5m]))",
    x=12,
    unit="reqps"
)

next_line()

etcd_requests = (
    "sum by(instance) (rate(etcd_requests_total"
    + API + "[5m]))"
)

etcd_errors = (
    "sum by(instance) (rate(etcd_request_errors_total"
    + API + "[5m]))"
)

panel(
    "Erreurs des requetes vers etcd",
    etcd_errors
    + " or on(instance) (0 * "
    + etcd_requests + ")",
    w=24,
    unit="reqps",
    description="Erreurs observees par les API servers."
)

next_line()


# ==========================================
# 5. STABILITE LONGHORN
# ==========================================

row("5. Stabilite des composants Longhorn")

LH = '{namespace="longhorn-system",job="kube-state-metrics"}'

panel(
    "Redemarrages Longhorn estimes sur 1h",
    "sum(increase("
    "kube_pod_container_status_restarts_total"
    + LH + "[1h]))",
    x=0,
    legend="Longhorn"
)

panel(
    "Redemarrages Longhorn par pod sur 1h",
    "topk(10, sum by(pod) (increase("
    "kube_pod_container_status_restarts_total"
    + LH + "[1h])) > 0)",
    x=12,
    legend="{{pod}}",
    description="Top 10 a chaque instant."
)

next_line()

panel(
    "Pods Longhorn par phase",
    "sum by(phase) (max by(pod,phase) ("
    "kube_pod_status_phase" + LH + " == 1))",
    x=0,
    legend="{{phase}}"
)

panel(
    "Derniers motifs de terminaison",
    "sum by(reason) (max by(pod,container,reason) ("
    "kube_pod_container_status_last_terminated_reason"
    + LH + " == 1))",
    x=12,
    legend="{{reason}}",
    description="Dernier motif connu, pas historique des incidents."
)

next_line()


# ==========================================
# 6. ALERTES
# ==========================================

row("6. Alertes natives et personnalisees")

panel(
    "Alertes Firing par severite",
    'sum by(severity) (ALERTS{'
    'alertstate="firing",'
    'severity=~"critical|warning|info"})',
    x=0,
    legend="{{severity}}"
)

panel(
    "Alertes Pending par severite",
    'sum by(severity) (ALERTS{'
    'alertstate="pending",'
    'severity=~"critical|warning|info"})',
    x=12,
    legend="{{severity}}"
)

next_line()

panel(
    "Detail des alertes actives",
    'ALERTS{severity=~"critical|warning|info"}',
    w=24,
    h=10,
    kind="table",
    description="Exclut Watchdog et InfoInhibitor."
)

next_line(10)


# ==========================================
# EXPORT JSON
# ==========================================

dashboard = {
    "uid": "mlops-cluster",
    "title": "MLOps - Cluster Diagnostics",
    "tags": ["mlops", "cluster", "diagnostics"],
    "timezone": "Europe/Paris",
    "schemaVersion": 39,
    "version": 1,
    "editable": False,
    "refresh": "2m",
    "time": {
        "from": "now-1h",
        "to": "now"
    },
    "links": [{
        "title": "MLOps Global Overview",
        "type": "link",
        "url": "/d/mlops-global",
        "targetBlank": False,
        "keepTime": True
    }],
    "panels": panels
}

output = ROOT / "dashboards" / "cluster.json"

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
