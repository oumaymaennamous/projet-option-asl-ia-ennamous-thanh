
#!/usr/bin/env python3

import json
import os
import signal
import subprocess
import tempfile
import time
import urllib.request
import urllib.parse


PROM = "http://127.0.0.1:9090"
AM = "http://127.0.0.1:9093"

JOB = "mlops-mlflow-health"
GROUP = "mlops.mlflow.rules"

ALERT = "MLOpsMlflowHealthProbeFailed"
COLLECTION_ALERT = "MLOpsMlflowProbeCollectionUnavailable"

ORIGINAL = "http://mlflow.mlops.svc:5000/health"
TEMPORARY = "http://mlflow.mlops.svc:5000/version"

PROBE = "mlflow-health"

POLL_INTERVAL = 15
TEST_TIMEOUT = 900
RESTORE_TIMEOUT = 600

http = urllib.request.build_opener(
    urllib.request.ProxyHandler({})
)


def now():
    return time.strftime(
        "%Y-%m-%d %H:%M:%S UTC",
        time.gmtime()
    )


def kubectl(*args):

    return subprocess.check_output(
        [
            "sudo", "-n", "kubectl",
            "--request-timeout=20s",
            *args
        ],
        text=True,
        timeout=30
    )


def api(base, path, params=None):

    url = base + path

    if params:
        url += "?" + urllib.parse.urlencode(params)

    with http.open(url, timeout=15) as response:
        result = json.load(response)

    if base == PROM:

        if result.get("status") != "success":
            raise RuntimeError("Erreur API Prometheus")

        return result["data"]

    return result


def query(metric, target):

    expression = (
        f'{metric}{{job="{JOB}",'
        f'instance="{target}"}}'
    )

    results = api(
        PROM,
        "/api/v1/query",
        {"query": expression}
    )["result"]

    if len(results) != 1:
        return None

    return float(results[0]["value"][1])


def get_probe():

    return json.loads(
        kubectl(
            "-n", "monitoring",
            "get", "probe", PROBE,
            "-o", "json"
        )
    )


def get_targets():

    data = api(
        PROM,
        "/api/v1/targets",
        {"state": "active"}
    )

    targets = {}

    for target in data["activeTargets"]:

        labels = target.get("labels", {})

        if labels.get("job") == JOB:

            instance = labels["instance"]

            if instance in targets:
                raise RuntimeError("Cible dupliquee")

            targets[instance] = target["health"]

    return targets


def get_alert_state(name):

    data = api(
        PROM,
        "/api/v1/rules",
        {"type": "alert"}
    )

    for group in data["groups"]:

        if group["name"] != GROUP:
            continue

        for rule in group["rules"]:

            if rule["name"] != name:
                continue

            if (
                rule.get("health") != "ok"
                or rule.get("lastError")
            ):
                raise RuntimeError(
                    f"Regle non saine : {name}"
                )

            return rule["state"]

    raise RuntimeError(
        f"Regle introuvable : {name}"
    )


def alertmanager_count():

    data = api(
        AM,
        "/api/v2/alerts",
        {"filter": f'alertname="{ALERT}"'}
    )

    return len(data)


def service_ip(namespace, name):

    return kubectl(
        "-n", namespace,
        "get", "svc", name,
        "-o", "jsonpath={.spec.clusterIP}"
    ).strip()


def mlflow_ready():

    try:

        with http.open(
            f"http://{MLFLOW_IP}:5000/health",
            timeout=10
        ) as response:

            return (
                response.status == 200
                and response.read(32) == b"OK"
            )

    except Exception as error:

        print("Erreur health MLflow :", error)
        return False


def check_ready(base):

    with http.open(
        base + "/-/ready",
        timeout=10
    ) as response:

        if response.status != 200:
            raise RuntimeError(
                f"Service non disponible : {base}"
            )


def make_patch(uid, before, after):

    path = "/spec/targets/staticConfig/static"

    return [
        {
            "op": "test",
            "path": "/metadata/uid",
            "value": uid
        },
        {
            "op": "test",
            "path": path,
            "value": before
        },
        {
            "op": "replace",
            "path": path,
            "value": after
        }
    ]


def patch_probe(patch, dry_run=False):

    args = [
        "-n", "monitoring",
        "patch", "probe", PROBE,
        "--type=json",
        "-p", json.dumps(patch)
    ]

    if dry_run:
        args.append("--dry-run=server")

    print(kubectl(*args).strip())


def restore_probe():

    print("\n=== RESTAURATION AUTOMATIQUE ===")

    for attempt in range(1, 6):

        try:

            current = get_probe()

            if current["metadata"]["uid"] != UID:

                print("UID modifie : restauration refusee.")
                return False

            targets = (
                current["spec"]["targets"]
                ["staticConfig"]["static"]
            )

            if targets == [ORIGINAL]:

                print("Cible originale deja presente.")
                return True

            if targets != [TEMPORARY]:

                print(
                    "Modification concurrente detectee."
                    " Restauration refusee."
                )
                return False

            patch_probe(RESTORE_PATCH)

            confirmed = get_probe()

            restored_targets = (
                confirmed["spec"]["targets"]
                ["staticConfig"]["static"]
            )

            if (
                confirmed["metadata"]["uid"] == UID
                and restored_targets == [ORIGINAL]
            ):
                print("Cible /health restauree.")
                return True

        except Exception as error:

            print(
                f"Restauration {attempt}/5 :",
                error
            )

        if attempt < 5:
            time.sleep(10)

    return False


def observe():

    targets = get_targets()

    up_normal = query("up", ORIGINAL)

    success_normal = query(
        "probe_success", ORIGINAL
    )

    up_test = query("up", TEMPORARY)

    success_test = query(
        "probe_success", TEMPORARY
    )

    regex_test = query(
        "probe_failed_due_to_regex",
        TEMPORARY
    )

    http_test = query(
        "probe_http_status_code",
        TEMPORARY
    )

    alert = get_alert_state(ALERT)

    collection = get_alert_state(
        COLLECTION_ALERT
    )

    received = alertmanager_count()

    ready = mlflow_ready()

    print("\n" + now())

    print("Cibles actives :", targets)

    print(
        "Sonde /health :",
        "up =", up_normal,
        "| success =", success_normal
    )

    print(
        "Sonde /version :",
        "up =", up_test,
        "| success =", success_test
    )

    print("HTTP /version :", http_test)
    print("Echec regex :", regex_test)
    print("Etat alerte :", alert)
    print("Alerte collecte :", collection)
    print("Alertmanager :", received)
    print("MLflow ready :", ready)

    return {
        "targets": targets,
        "up_normal": up_normal,
        "success_normal": success_normal,
        "up_test": up_test,
        "success_test": success_test,
        "regex_test": regex_test,
        "http_test": http_test,
        "alert": alert,
        "collection": collection,
        "received": received,
        "ready": ready
    }


def interrupt(signum, frame):

    raise KeyboardInterrupt(
        f"Signal recu : {signum}"
    )


signal.signal(signal.SIGTERM, interrupt)
signal.signal(signal.SIGHUP, interrupt)


# ============================================================
# 1. Verification initiale
# ============================================================

print("=== 1. VERIFICATION INITIALE ===")

check_ready(PROM)
check_ready(AM)

MLFLOW_IP = service_ip("mlops", "mlflow")

print(
    kubectl(
        "-n", "mlops",
        "get", "pods",
        "-l", "app.kubernetes.io/instance=mlflow",
        "-o", "wide"
    )
)

initial = observe()

if not (
    initial["targets"] == {ORIGINAL: "up"}
    and initial["up_normal"] == 1
    and initial["success_normal"] == 1
    and initial["alert"] == "inactive"
    and initial["collection"] == "inactive"
    and initial["received"] == 0
    and initial["ready"]
):
    raise SystemExit(
        "Conditions initiales non satisfaites."
        " Aucune modification."
    )

config = get_probe()

owner = config["metadata"].get(
    "labels", {}
).get("app.kubernetes.io/part-of")

if owner != "mlops-observability":
    raise SystemExit(
        "Ressource non geree par notre projet."
    )

if config["spec"].get("module") != "mlflow_health":
    raise SystemExit("Module Blackbox inattendu.")

original_targets = (
    config["spec"]["targets"]
    ["staticConfig"]["static"]
)

if original_targets != [ORIGINAL]:

    raise SystemExit(
        "Configuration initiale inattendue."
    )

UID = config["metadata"]["uid"]


# ============================================================
# 2. Preparation et sauvegarde
# ============================================================

TEST_PATCH = make_patch(
    UID,
    [ORIGINAL],
    [TEMPORARY]
)

RESTORE_PATCH = make_patch(
    UID,
    [TEMPORARY],
    [ORIGINAL]
)

print("\n=== 2. VALIDATION DRY-RUN ===")

patch_probe(TEST_PATCH, dry_run=True)

answer = input(
    "Autoriser la simulation /version ? (oui/non) "
)

if answer.strip().lower() != "oui":

    raise SystemExit(
        "Test annule. Aucune modification."
    )

with tempfile.NamedTemporaryFile(
    mode="w",
    prefix="mlflow-restore-",
    suffix=".json",
    dir=os.path.expanduser("~"),
    delete=False
) as backup:

    json.dump(
        RESTORE_PATCH,
        backup,
        indent=2
    )

    BACKUP = backup.name

print("Fichier de restauration :", BACKUP)


# ============================================================
# 3. Simulation et observation
# ============================================================

failure_seen = False
pending_seen = False
firing_seen = False
received_seen = False

restored = False
resolved = False

application_ready = True


def record(observation):

    global failure_seen
    global pending_seen
    global firing_seen
    global received_seen
    global application_ready

    if (
        observation["up_test"] == 1
        and observation["success_test"] == 0
        and observation["http_test"] == 200
        and observation["regex_test"] == 1
    ):
        failure_seen = True

    if observation["alert"] == "pending":
        pending_seen = True

    if observation["alert"] == "firing":

        firing_seen = True

        if observation["received"] > 0:
            received_seen = True

    if not observation["ready"]:
        application_ready = False


try:

    print("\n=== 3. SIMULATION ===")
    print(now())

    patch_probe(TEST_PATCH)

    print("\n=== 4. OBSERVATION DE L'ALERTE ===")

    deadline = time.monotonic() + TEST_TIMEOUT

    while time.monotonic() < deadline:

        # Controle direct, meme si Prometheus est indisponible.

        if not mlflow_ready():

            application_ready = False

            print(
                "MLflow non confirme disponible."
                " Arret de la simulation."
            )

            break

        try:

            observation = observe()

            record(observation)

        except Exception as error:

            print("[ERREUR LECTURE]", error)

            time.sleep(POLL_INTERVAL)
            continue

        if not application_ready:

            print("Disponibilite MLflow non confirmee.")
            break

        if (
            observation["collection"] != "inactive"
        ):
            print("Alerte de collecte inattendue.")
            break

        if (
            failure_seen
            and firing_seen
            and received_seen
        ):
            print("\nDECLENCHEMENT CONFIRME.")

            # Court delai pour une eventuelle capture.

            for _ in range(3):

                time.sleep(10)

                if not mlflow_ready():
                    application_ready = False
                    break

            break

        time.sleep(POLL_INTERVAL)

except KeyboardInterrupt:

    print("\nTest interrompu par l'utilisateur.")

except Exception as error:

    print("\nErreur pendant le test :", error)

finally:

    restored = restore_probe()


# ============================================================
# 4. Verification du retour a la normale
# ============================================================

if restored:

    print("\n=== 5. VERIFICATION DE LA RESOLUTION ===")

    deadline = time.monotonic() + RESTORE_TIMEOUT

    while time.monotonic() < deadline:

        try:

            observation = observe()

            # Un declenchement tardif reste observable,
            # comme pendant le test MinIO.

            record(observation)

            if (
                observation["targets"] == {ORIGINAL: "up"}
                and observation["up_normal"] == 1
                and observation["success_normal"] == 1
                and observation["alert"] == "inactive"
                and observation["collection"] == "inactive"
                and observation["received"] == 0
                and observation["ready"]
            ):

                resolved = True
                break

        except Exception as error:

            print("[ERREUR LECTURE]", error)

        time.sleep(POLL_INTERVAL)


# ============================================================
# 5. Bilan
# ============================================================

print("\n=== BILAN FINAL ===")

print("Echec regex valide :", failure_seen)
print("Passage Pending observe :", pending_seen)
print("Passage Firing observe :", firing_seen)
print("Reception Alertmanager :", received_seen)
print("Configuration restauree :", restored)
print("Resolution validee :", resolved)
print("MLflow ready aux controles :", application_ready)

print(
    kubectl(
        "-n", "mlops",
        "get", "pods", "-o", "wide"
    )
)

success = all([
    failure_seen,
    pending_seen,
    firing_seen,
    received_seen,
    restored,
    resolved,
    application_ready
])

if success:

    print("\nVALIDATION COMPLETE.")

    os.unlink(BACKUP)

else:

    print("\nVALIDATION INCOMPLETE.")

    print(
        "Fichier de restauration conserve :",
        BACKUP
    )

    raise SystemExit(1)