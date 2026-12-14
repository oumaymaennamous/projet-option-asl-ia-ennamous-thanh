
#!/usr/bin/env bash

# ============================================================
# Configuration de la supervision MinIO.
#
# - Compte IAM dedie avec permissions minimales.
# - Authentification Prometheus par Bearer Token.
# - Aucun changement du StatefulSet MinIO.
# - Aucun changement du Secret root.
# - Aucun secret enregistre dans le depot Git.
# ============================================================

set -Eeuo pipefail

MODE="${1:---check}"

case "$MODE" in
    --check|--apply) ;;
    *)
        echo "Usage : $0 [--check|--apply]"
        exit 1
        ;;
esac

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

POLICY_FILE="$BASE_DIR/monitoring/minio/policy.json"

SERVER_IP="192.168.122.53"
SSH_USER="ubuntu"
SSH_KEY="$HOME/.ssh/mlops-j2"

SSH_OPTS=(
    -i "$SSH_KEY"
    -o BatchMode=yes
    -o StrictHostKeyChecking=yes
    -o ConnectTimeout=10
)

# Verifications locales.
[[ -f "$POLICY_FILE" ]] || {
    echo "Fichier policy.json absent."
    exit 1
}

python3 -m json.tool "$POLICY_FILE" >/dev/null

# Transmettre uniquement la politique, sans identifiants.
POLICY_B64="$(base64 -w0 "$POLICY_FILE")"

# Execution distante sur server-1.
ssh "${SSH_OPTS[@]}" "$SSH_USER@$SERVER_IP" \
    bash -s -- "$MODE" "$POLICY_B64" <<'REMOTE'

set -Eeuo pipefail
umask 077

MODE="$1"
POLICY_B64="$2"

NS="mlops"

MC="$HOME/.local/bin/mc"

IAM_USER="minio-prometheus"
IAM_POLICY="mlops-prometheus-metrics"

K8S_SECRET="minio-prometheus-auth"

WORKDIR="$(mktemp -d)"

CREATED_USER=0
CREATED_POLICY=0
CREATED_SECRET=0
SUCCESS=0

k() {
    sudo -n kubectl --request-timeout=20s "$@"
}

mc_cmd() {
    "$MC" \
        --config-dir "$WORKDIR/mc" \
        --disable-pager \
        --no-color "$@"
}

# Nettoyage et restauration en cas d'echec.
cleanup() {

    local rc=$?

    trap - EXIT INT TERM
    set +e

    if [[ "$SUCCESS" == "0" ]]; then

        if [[ "$CREATED_SECRET" == "1" ]]; then
            k delete secret "$K8S_SECRET" \
                -n "$NS" --ignore-not-found
        fi

        if [[ "$CREATED_USER" == "1" ]]; then
            echo "Suppression du compte cree pendant cette execution."

            mc_cmd admin user remove \
                rootj3 "$IAM_USER" \
                >/dev/null 2>&1 ||
                echo "ATTENTION : nettoyage IAM utilisateur non confirme."
        fi

        if [[ "$CREATED_POLICY" == "1" ]]; then
            echo "Suppression de la politique creee."

            mc_cmd admin policy remove \
                rootj3 "$IAM_POLICY" \
                >/dev/null 2>&1 ||
                echo "ATTENTION : nettoyage IAM politique non confirme."
        fi

    fi

    unset ROOT_USER ROOT_PASSWORD
    unset MONITOR_PASSWORD
    unset MC_HOST_rootj3 MC_HOST_monitorj3

    rm -rf -- "$WORKDIR"

    exit "$rc"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "=== 1. Verification des outils ==="

test -x "$MC"

command -v python3 >/dev/null
command -v openssl >/dev/null
command -v curl >/dev/null

echo "Outils disponibles."

echo
echo "=== 2. Verification du cluster ==="

k get nodes
k top nodes
k get pods -n "$NS" -o wide

# Utiliser l'adresse actuelle du Service MinIO.
MINIO_IP="$(
    k get svc minio -n "$NS" \
        -o jsonpath='{.spec.clusterIP}'
)"

[[ -n "$MINIO_IP" && "$MINIO_IP" != "None" ]]

MINIO_URL="http://${MINIO_IP}:9000"

curl -fsS --max-time 10 \
    "$MINIO_URL/minio/health/live" >/dev/null

curl -fsS --max-time 10 \
    "$MINIO_URL/minio/health/ready" >/dev/null

echo "MinIO disponible et pret."

echo
echo "=== 3. Recuperation securisee des identifiants ==="

ROOT_USER="$(
    k get secret minio-secret -n "$NS" \
        -o jsonpath='{.data.MINIO_ROOT_USER}' |
    base64 -d
)"

ROOT_PASSWORD="$(
    k get secret minio-secret -n "$NS" \
        -o jsonpath='{.data.MINIO_ROOT_PASSWORD}' |
    base64 -d
)"

[[ -n "$ROOT_USER" && -n "$ROOT_PASSWORD" ]]

export ROOT_USER ROOT_PASSWORD MINIO_URL

export MC_HOST_rootj3="$(
    python3 -c '
import os
from urllib.parse import quote, urlsplit

url = urlsplit(os.environ["MINIO_URL"])

user = quote(os.environ["ROOT_USER"], safe="")
password = quote(os.environ["ROOT_PASSWORD"], safe="")

print(f"{url.scheme}://{user}:{password}@{url.netloc}")
'
)"

unset ROOT_USER ROOT_PASSWORD

# Verifier la connexion administrative.
mc_cmd admin info rootj3

echo
echo "=== 4. Verification des ressources existantes ==="

USERS="$(mc_cmd admin user list rootj3)"
POLICIES="$(mc_cmd admin policy list rootj3)"

EXISTING_SECRET="$(
    k get secret "$K8S_SECRET" -n "$NS" \
        --ignore-not-found -o name
)"

if grep -Fwq "$IAM_USER" <<< "$USERS"; then
    echo "ARRET : utilisateur IAM deja existant."
    exit 1
fi

if grep -Fxq "$IAM_POLICY" <<< "$POLICIES"; then
    echo "ARRET : politique IAM deja existante."
    exit 1
fi

if [[ -n "$EXISTING_SECRET" ]]; then
    echo "ARRET : Secret Kubernetes deja existant."
    exit 1
fi

echo "Aucun conflit detecte."

# Recuperer la politique depuis n2.
printf '%s' "$POLICY_B64" |
    base64 -d > "$WORKDIR/policy.json"

# Verifier precisement le contenu de la politique.
python3 - "$WORKDIR/policy.json" <<'PY'
import json
import sys

with open(sys.argv[1]) as f:
    policy = json.load(f)

expected = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": ["admin:Prometheus"],
            "Resource": ["*"]
        }
    ]
}

if policy != expected:
    raise SystemExit("Politique IAM inattendue.")

print("Politique de moindre privilege validee.")
PY

if [[ "$MODE" == "--check" ]]; then

    echo
    echo "=== VERIFICATIONS PREALABLES REUSSIES ==="
    echo "Aucune ressource IAM ou Kubernetes modifiee."

    SUCCESS=1
    exit 0

fi

echo
echo "=== 5. Creation de la politique IAM ==="

mc_cmd admin policy create \
    rootj3 "$IAM_POLICY" "$WORKDIR/policy.json"

CREATED_POLICY=1

echo
echo "=== 6. Creation du compte de supervision ==="

MONITOR_PASSWORD="$(openssl rand -hex 32)"

# Masquer la sortie potentiellement sensible.
mc_cmd admin user add \
    rootj3 "$IAM_USER" "$MONITOR_PASSWORD" \
    > "$WORKDIR/user-add.log" 2>&1 || {
        echo "ERREUR : creation utilisateur impossible."
        exit 1
    }

CREATED_USER=1

mc_cmd admin policy attach \
    rootj3 "$IAM_POLICY" \
    --user "$IAM_USER"

echo "Compte et politique configures."

echo
echo "=== 7. Generation du jeton Prometheus ==="

export IAM_USER MONITOR_PASSWORD

export MC_HOST_monitorj3="$(
    python3 -c '
import os
from urllib.parse import quote, urlsplit

url = urlsplit(os.environ["MINIO_URL"])

user = quote(os.environ["IAM_USER"], safe="")
password = quote(os.environ["MONITOR_PASSWORD"], safe="")

print(f"{url.scheme}://{user}:{password}@{url.netloc}")
'
)"

unset MONITOR_PASSWORD

# Le fichier genere contient un jeton sensible.
# Ne jamais afficher son contenu.
mc_cmd admin prometheus generate \
    monitorj3 cluster --api-version v2 \
    > "$WORKDIR/prometheus-config.yaml" \
    2> "$WORKDIR/generate.log" || {
        echo "ERREUR : generation du jeton impossible."
        exit 1
    }

# Extraire le jeton sans l'afficher.
python3 - "$WORKDIR" <<'PY'
import pathlib
import re
import sys

directory = pathlib.Path(sys.argv[1])

config = (
    directory / "prometheus-config.yaml"
).read_text()

match = re.search(
    r"(?m)^\s*bearer_token:\s*(\S+)",
    config
)

if not match:
    raise SystemExit("Bearer Token introuvable.")

token = match.group(1).strip("\"'")

if not re.fullmatch(
    r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+",
    token
):
    raise SystemExit("Format JWT inattendu.")

(directory / "token").write_text(token)

print("Jeton Prometheus extrait.")
PY

echo
echo "=== 8. Test des endpoints authentifies ==="

# Effectuer les requetes sans exposer le jeton
# dans les arguments des processus.
python3 - "$WORKDIR/token" "$MINIO_URL" <<'PY'
import pathlib
import re
import sys
import urllib.request
import urllib.error

token = pathlib.Path(sys.argv[1]).read_text().strip()
base_url = sys.argv[2]

endpoints = [
    "/minio/v2/metrics/cluster",
    "/minio/v2/metrics/node",
    "/minio/v2/metrics/bucket",
    "/minio/v2/metrics/resource"
]

cluster_ok = False

for path in endpoints:

    request = urllib.request.Request(
        base_url + path,
        headers={
            "Authorization": "Bearer " + token
        }
    )

    try:
        with urllib.request.urlopen(
            request, timeout=15
        ) as response:

            content = response.read().decode(
                "utf-8", errors="replace"
            )

            metrics = set()

            for line in content.splitlines():
                match = re.match(
                    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)"
                    r"(?:\{|\s)",
                    line
                )

                if match:
                    metrics.add(match.group(1))

            print(
                path,
                "| HTTP", response.status,
                "| Metriques :", len(metrics)
            )

            if path.endswith("/cluster"):
                cluster_ok = (
                    response.status == 200
                    and len(metrics) > 0
                )

    except urllib.error.HTTPError as error:
        print(path, "| HTTP", error.code)

    except Exception as error:
        print(path, "| Erreur :", type(error).__name__)

if not cluster_ok:
    raise SystemExit(
        "ERREUR : endpoint cluster non valide."
    )

print("Collecte authentifiee validee.")
PY

echo
echo "=== 9. Creation du Secret Kubernetes ==="

# Valider la creation avant application.
k create secret generic "$K8S_SECRET" \
    -n "$NS" \
    --from-file=token="$WORKDIR/token" \
    --dry-run=server -o name

# create plutot que apply : aucun ecrasement.
k create secret generic "$K8S_SECRET" \
    -n "$NS" \
    --from-file=token="$WORKDIR/token"

CREATED_SECRET=1

echo
echo "=== 10. Verification finale ==="

k get secret "$K8S_SECRET" -n "$NS"

k get pod minio-0 -n "$NS"

curl -fsS --max-time 10 \
    "$MINIO_URL/minio/health/ready" >/dev/null

SUCCESS=1

echo
echo "=== CONFIGURATION MINIO REUSSIE ==="
echo "Compte IAM : $IAM_USER"
echo "Politique  : $IAM_POLICY"
echo "Secret     : $K8S_SECRET"
echo "Aucun redemarrage MinIO demande."

REMOTE
