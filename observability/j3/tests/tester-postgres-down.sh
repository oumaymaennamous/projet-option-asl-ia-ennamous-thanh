
#!/usr/bin/env bash
# ============================================================
# Test fonctionnel de l'alerte MLOpsPostgresDown.
#
# Simulation d'une perte de connexion SQL depuis l'exporter.
# PostgreSQL et les donnees MLflow ne sont pas modifies.
# Restauration automatique du Deployment apres le test.
# ============================================================

set -Eeuo pipefail

NS="mlops"
DEPLOYMENT="postgres-exporter"
MAX_TEST_SECONDS=480

PROM="http://127.0.0.1:9090"
AM="http://127.0.0.1:9093"

BACKUP="$(mktemp "$HOME/postgres-exporter-backup.XXXXXX.json")"
chmod 600 "$BACKUP"

MODIFIED=0

k() {
    sudo kubectl --request-timeout=20s "$@"
}

# Restaurer les arguments et la strategie initiaux.
restore() {
    local rc=$?

    trap - EXIT INT TERM

    if [[ "$MODIFIED" == "1" ]]; then

        echo
        echo "=== RESTAURATION AUTOMATIQUE ==="

        local restored=0

        for attempt in 1 2 3 4 5; do

            if k patch deployment "$DEPLOYMENT" \
                -n "$NS" --type=json \
                --patch-file "$BACKUP"; then

                restored=1
                break

            fi

            echo "Nouvelle tentative de restauration..."
            sleep 10

        done

        if [[ "$restored" == "1" ]] &&
            sudo kubectl rollout status \
                deployment/"$DEPLOYMENT" \
                -n "$NS" --timeout=180s; then

            echo "Configuration initiale restauree."
            rm -f "$BACKUP"

        else

            echo "ERREUR : restauration non confirmee."
            echo "Fichier de restauration conserve : $BACKUP"
            echo "Une intervention manuelle est necessaire."
            exit 1

        fi

    else

        rm -f "$BACKUP"

    fi

    exit "$rc"
}

trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "=== 1. Verification initiale ==="

k get deployment "$DEPLOYMENT" -n "$NS"
k get pod postgres-0 -n "$NS"

curl -fsS --max-time 10 "$AM/-/ready"
echo

# Fonction d'interrogation des metriques Prometheus.
metric() {
    curl -fsSG --max-time 15 \
        "$PROM/api/v1/query" \
        --data-urlencode "query=$1" |
    python3 -c '
import json
import sys

data = json.load(sys.stdin)

if data.get("status") != "success":
    raise SystemExit(1)

results = data["data"]["result"]

if len(results) != 1:
    raise SystemExit("Une seule serie attendue")

print(results[0]["value"][1])
'
}

PG='{namespace="mlops",service="postgres-exporter"}'

UP="$(metric "up$PG")"
PG_UP="$(metric "pg_up$PG")"

echo "up initial    : $UP"
echo "pg_up initial : $PG_UP"

if [[ "$UP" != "1" || "$PG_UP" != "1" ]]; then

    echo "ERREUR : etat initial non valide."
    exit 1

fi

echo "=== 2. Sauvegarde de la configuration ==="

k get deployment "$DEPLOYMENT" -n "$NS" -o json |
python3 -c '
import json
import sys

d = json.load(sys.stdin)
spec = d["spec"]
containers = spec["template"]["spec"]["containers"]

if spec["replicas"] != 1:
    raise SystemExit("Une seule replique attendue")

if containers[0]["name"] != "postgres-exporter":
    raise SystemExit("Conteneur inattendu")

args = containers[0]["args"]

expected = [
    "--datasource.uri=postgres.mlops.svc:5432/mlflow?sslmode=disable"
]

if args != expected:
    raise SystemExit("Arguments differents de la configuration validee")

patch = [
    {
        "op": "replace",
        "path": "/spec/template/spec/containers/0/args",
        "value": args
    },
    {
        "op": "replace",
        "path": "/spec/strategy",
        "value": spec["strategy"]
    }
]

print(json.dumps(patch))
' > "$BACKUP"

echo "Configuration de restauration : $BACKUP"

echo "=== 3. Confirmation ==="

read -r -p \
    "Autoriser la simulation temporaire sur l'exporter ? (oui/non) " \
    answer

if [[ "$answer" != "oui" ]]; then

    echo "Test annule."
    exit 0

fi

echo "=== 4. Simulation de la perte de connexion ==="

PATCH='[
  {
    "op": "replace",
    "path": "/spec/strategy",
    "value": {"type": "Recreate"}
  },
  {
    "op": "replace",
    "path": "/spec/template/spec/containers/0/args",
    "value": [
      "--datasource.uri=127.0.0.1:1/mlflow?sslmode=disable&connect_timeout=3"
    ]
  }
]'

# Validation avant modification.
k patch deployment "$DEPLOYMENT" \
    -n "$NS" --type=json \
    -p "$PATCH" --dry-run=server

# Activer la restauration avant la modification.
MODIFIED=1

k patch deployment "$DEPLOYMENT" \
    -n "$NS" --type=json -p "$PATCH"

sudo kubectl rollout status \
    deployment/"$DEPLOYMENT" \
    -n "$NS" --timeout=180s

echo "=== 5. Observation de l'alerte ==="

START=$SECONDS

while (( SECONDS - START < MAX_TEST_SECONDS )); do

    echo
    date -u '+%Y-%m-%d %H:%M:%S UTC'

    echo "up    = $(metric "up$PG" || echo indisponible)"
    echo "pg_up = $(metric "pg_up$PG" || echo indisponible)"

    STATE="$(
        curl -fsS --max-time 15 \
            "$PROM/api/v1/rules?type=alert" |
        python3 -c '
import json
import sys

data = json.load(sys.stdin)

for group in data["data"]["groups"]:
    for rule in group["rules"]:
        if rule["name"] == "MLOpsPostgresDown":
            print(rule["state"])
            raise SystemExit(0)

raise SystemExit("Regle non trouvee")
'
    )" || STATE="unknown"

    echo "Etat MLOpsPostgresDown : $STATE"

    if [[ "$STATE" == "firing" ]]; then

        echo "Alerte declenchee dans Prometheus."

        RECEIVED="$(
            curl -fsS --max-time 15 "$AM/api/v2/alerts" |
            python3 -c '
import json
import sys

alerts = json.load(sys.stdin)

matches = [
    a for a in alerts
    if a.get("labels", {}).get("alertname")
       == "MLOpsPostgresDown"
]

print(len(matches))
'
        )" || RECEIVED=0

        echo "Alertes recues par Alertmanager : $RECEIVED"

        if [[ "$RECEIVED" =~ ^[0-9]+$ ]] &&
            (( RECEIVED > 0 )); then

            echo "=== TEST DE DECLENCHEMENT REUSSI ==="

            echo "Faire les captures Grafana et Alertmanager."
            echo "Restauration dans 60 secondes."
            echo "Appuyer sur Entree pour restaurer plus tot."

            read -r -t 60 || true

            exit 0

        fi

    fi

    sleep 15

done

echo "Delai maximal atteint sans validation complete."
echo "Restauration automatique."

exit 1