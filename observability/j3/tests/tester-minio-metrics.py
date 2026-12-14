
#!/usr/bin/env python3
"""
Test fonctionnel de MLOpsMinioMetricsUnavailable.

Simulation : retrait temporaire de l'endpoint resource.
Restauration automatique du ServiceMonitor.

Aucune modification du StatefulSet MinIO,
du Service applicatif, des donnees ou des Secrets.
"""

import json
import signal
import subprocess
import tempfile
import time
import urllib.request
import urllib.parse

from datetime import datetime, timezone
from pathlib import Path


PROM = "http://127.0.0.1:9090"
AM = "http://127.0.0.1:9093"

ALERT = "MLOpsMinioMetricsUnavailable"
GROUP = "mlops.minio.rules"

EXPECTED = {"cluster", "node", "bucket", "resource"}
DEGRADED = EXPECTED - {"resource"}

SELECTOR = (
    '{namespace="mlops",service="minio-metrics",'
    'metrics_scope=~"cluster|node|bucket|resource"}'
)

COUNT_UP = (
    "count(count by (metrics_scope) "
    f"(up{SELECTOR} == 1)) or vector(0)"
)


# ============================================================
# 1. Fonctions utilitaires
# ============================================================

def k(*args):

    return subprocess.check_output(
        [
            "sudo", "-n", "kubectl",
            "--request-timeout=20s",
            "-n", "mlops",
            *args
        ],
        text=True,
        timeout=30
    )


def get_monitor():

    return json.loads(
        k("get", "servicemonitor", "minio", "-o", "json")
    )


def api(base, path, params=None):

    url = base + path

    if params:
        url += "?" + urllib.parse.urlencode(params)

    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)


def ready(url):

    with urllib.request.urlopen(url, timeout=10) as response:
        return response.status == 200


def timestamp():

    return datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )


def alert_state():

    data = api(PROM, "/api/v1/rules", {"type": "alert"})

    for group in data["data"]["groups"]:

        if group["name"] != GROUP:
            continue

        for rule in group["rules"]:

            if rule["name"] == ALERT:

                if rule.get("health") != "ok":
                    raise RuntimeError("Regle en mauvaise sante")

                return rule["state"]

    raise RuntimeError("Regle non trouvee")


def alertmanager_count():

    data = api(
        AM,
        "/api/v2/alerts",
        {"filter": f'alertname="{ALERT}"'}
    )

    return len(data)


def target_status():

    data = api(
        PROM,
        "/api/v1/targets",
        {"state": "active"}
    )

    targets = {}

    for target in data["data"]["activeTargets"]:

        labels = target.get("labels", {})

        if (
            labels.get("namespace") == "mlops"
            and labels.get("service") == "minio-metrics"
        ):

            scope = labels.get("metrics_scope")

            if scope in targets:
                raise RuntimeError("Scope duplique")

            targets[scope] = target["health"]

    return targets


def count_up():

    data = api(
        PROM,
        "/api/v1/query",
        {"query": COUNT_UP}
    )

    results = data["data"]["result"]

    if len(results) != 1:
        raise RuntimeError("Une seule valeur attendue")

    return float(results[0]["value"][1])


def targets_healthy(targets, expected):

    return (
        set(targets) == expected
        and all(v == "up" for v in targets.values())
    )


def make_patch(uid, before, after):

    return [
        {
            "op": "test",
            "path": "/metadata/uid",
            "value": uid
        },
        {
            "op": "test",
            "path": "/spec/endpoints",
            "value": before
        },
        {
            "op": "replace",
            "path": "/spec/endpoints",
            "value": after
        }
    ]


def patch_monitor(patch, dry_run=False):

    args = [
        "patch", "servicemonitor", "minio",
        "--type=json",
        "-p", json.dumps(patch)
    ]

    if dry_run:
        args.append("--dry-run=server")

    print(k(*args).strip())


# ============================================================
# 2. Verification initiale
# ============================================================

print("=== 1. VERIFICATION INITIALE ===")

if not ready(PROM + "/-/ready"):
    raise SystemExit("Prometheus non disponible")

if not ready(AM + "/-/ready"):
    raise SystemExit("Alertmanager non disponible")

print(k("get", "pod", "minio-0").strip())

minio_ip = k(
    "get", "svc", "minio",
    "-o", "jsonpath={.spec.clusterIP}"
).strip()

MINIO_HEALTH = (
    f"http://{minio_ip}:9000/minio/health/ready"
)

if not ready(MINIO_HEALTH):
    raise SystemExit("MinIO non disponible")

targets = target_status()

print("Cibles initiales :", targets)
print("Etat alerte :", alert_state())

if not targets_healthy(targets, EXPECTED):
    raise SystemExit("Quatre cibles UP attendues")

if count_up() != 4:
    raise SystemExit("Quatre scopes UP attendus")

if alert_state() != "inactive":
    raise SystemExit("Alerte deja active")

if alertmanager_count() != 0:
    raise SystemExit("Alerte deja presente dans Alertmanager")


# ============================================================
# 3. Sauvegarde de la configuration
# ============================================================

print("\n=== 2. SAUVEGARDE ===")

monitor = get_monitor()

labels = monitor["metadata"].get("labels", {})

if labels.get("app.kubernetes.io/part-of") != \
        "mlops-observability":
    raise SystemExit("ServiceMonitor non gere par notre equipe")

uid = monitor["metadata"]["uid"]

original = monitor["spec"]["endpoints"]

paths = {
    "/minio/v2/metrics/" + scope
    for scope in EXPECTED
}

if (
    len(original) != 4
    or {e.get("path") for e in original} != paths
):
    raise SystemExit("Configuration inattendue")

temporary = [
    endpoint for endpoint in original
    if endpoint["path"] != "/minio/v2/metrics/resource"
]

simulation_patch = make_patch(uid, original, temporary)
restore_patch = make_patch(uid, temporary, original)

# Fichier protege, utilisable pour une restauration manuelle.
with tempfile.NamedTemporaryFile(
    mode="w",
    prefix="minio-restore-",
    suffix=".json",
    dir=Path.home(),
    delete=False
) as backup:

    json.dump(restore_patch, backup, indent=2)
    backup_path = Path(backup.name)

print("Fichier de restauration :", backup_path)


# ============================================================
# 4. Restauration automatique
# ============================================================

def restore():

    print("\n=== RESTAURATION AUTOMATIQUE ===")

    for attempt in range(1, 6):

        try:

            current = get_monitor()

            if current["metadata"]["uid"] != uid:
                print("Objet remplace : restauration refusee")
                return False

            endpoints = current["spec"]["endpoints"]

            if endpoints == original:

                print("Configuration initiale confirmee.")
                return True

            if endpoints != temporary:

                print("Modification concurrente detectee.")
                print("Restauration automatique refusee.")
                return False

            patch_monitor(restore_patch)

            if get_monitor()["spec"]["endpoints"] == original:

                print("Quatre endpoints restaures.")
                return True

        except Exception as error:

            print(
                f"Tentative {attempt}/5 :",
                type(error).__name__
            )

        if attempt < 5:
            time.sleep(10)

    return False


def terminate(signum, frame):

    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, terminate)


# ============================================================
# 5. Simulation de la perte de collecte
# ============================================================

print("\n=== 3. VALIDATION DRY-RUN ===")

patch_monitor(simulation_patch, dry_run=True)

answer = input(
    "Autoriser le retrait temporaire de resource ? (oui/non) "
)

if answer.strip().lower() != "oui":

    backup_path.unlink()
    raise SystemExit("Test annule.")

success = False
restored = False
pending_seen = False

try:

    print("\n=== 4. SIMULATION ===")
    print(timestamp())

    patch_monitor(simulation_patch)

    print("\n=== 5. OBSERVATION DE L'ALERTE ===")

    deadline = time.monotonic() + 480

    while time.monotonic() < deadline:

        print("\n" + timestamp())

        try:

            targets = target_status()
            count = count_up()
            state = alert_state()
            received = alertmanager_count()
            minio_ready = ready(MINIO_HEALTH)

            print("Cibles :", targets)
            print("Scopes UP :", count)
            print("Etat alerte :", state)
            print("Alertmanager :", received)
            print("MinIO ready :", minio_ready)

            if state == "pending":
                pending_seen = True

            if not minio_ready:

                print("MinIO non disponible : arret du test.")
                break

            if (
                targets_healthy(targets, DEGRADED)
                and count == 3
                and state == "firing"
                and received > 0
            ):

                success = True

                print("\n=== DECLENCHEMENT VALIDE ===")
                print("Passage Pending observe :", pending_seen)

                # Courte fenetre pour les captures Grafana.
                print("Restauration dans 60 secondes.")
                time.sleep(60)

                break

        except Exception as error:

            print(
                "Erreur de lecture :",
                type(error).__name__
            )

        time.sleep(15)

    if not success:
        print("Declenchement non confirme.")

except KeyboardInterrupt:

    print("\nInterruption demandee.")

except Exception as error:

    print("Erreur :", error)

finally:

    restored = restore()

    if not restored:

        print("ATTENTION : restauration non confirmee.")
        print("Fichier conserve :", backup_path)


if not restored:
    raise SystemExit(1)


# ============================================================
# 6. Verification du retour a la normale
# ============================================================

print("\n=== 6. VERIFICATION DE LA RESOLUTION ===")

deadline = time.monotonic() + 300
resolved = False

while time.monotonic() < deadline:

    print("\n" + timestamp())

    try:

        targets = target_status()
        count = count_up()
        state = alert_state()
        received = alertmanager_count()
        minio_ready = ready(MINIO_HEALTH)

        print("Cibles :", targets)
        print("Scopes UP :", count)
        print("Etat alerte :", state)
        print("Alertmanager :", received)
        print("MinIO ready :", minio_ready)

        if (
            targets_healthy(targets, EXPECTED)
            and count == 4
            and state == "inactive"
            and received == 0
            and minio_ready
        ):

            resolved = True
            break

    except Exception as error:

        print("Erreur de lecture :", type(error).__name__)

    time.sleep(15)


print("\n=== BILAN FINAL ===")
print("Declenchement valide :", success)
print("Passage Pending observe :", pending_seen)
print("Configuration restauree :", restored)
print("Resolution validee :", resolved)

print(k("get", "pods", "-o", "wide").strip())

if success and restored and resolved:

    backup_path.unlink()

    print("\nTEST MINIO REUSSI.")

else:

    print("Validation incomplete.")
    print("Fichier de restauration conserve :", backup_path)

    raise SystemExit(1)