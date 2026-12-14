
#!/usr/bin/env bash

# ============================================================
# Deploiement de la collecte native des metriques MinIO.
#
# Ressources gerees :
#   - Service minio-metrics
#   - ServiceMonitor minio
#
# Aucun changement du StatefulSet MinIO.
# Aucun changement du Service applicatif minio.
# Aucun changement des identifiants existants.
# ============================================================

set -Eeuo pipefail

MODE="${1:---dry-run}"

case "$MODE" in
    --dry-run|--apply) ;;
    *)
        echo "Usage : $0 [--dry-run|--apply]"
        exit 1
        ;;
esac

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

SERVER_IP="192.168.122.53"
SSH_USER="ubuntu"
SSH_KEY="$HOME/.ssh/mlops-j2"

NS="mlops"

SSH_OPTS=(
    -i "$SSH_KEY"
    -o BatchMode=yes
    -o StrictHostKeyChecking=yes
    -o ConnectTimeout=10
)

MANIFESTS=(
    "$BASE_DIR/monitoring/minio/service.yaml"
    "$BASE_DIR/monitoring/minio/servicemonitor.yaml"
)

remote_k() {
    ssh "${SSH_OPTS[@]}" \
        "$SSH_USER@$SERVER_IP" \
        sudo -n kubectl --request-timeout=30s "$@"
}

# Reessayer uniquement les operations de lecture.
retry_read() {

    local attempt

    for attempt in 1 2 3 4 5; do

        if remote_k "$@"; then
            return 0
        fi

        echo "Echec lecture API : tentative $attempt/5" >&2

        if (( attempt < 5 )); then
            sleep 10
        fi

    done

    return 1
}

echo "=== 1. Verification des fichiers ==="

for manifest in "${MANIFESTS[@]}"; do

    if [[ ! -s "$manifest" ]]; then
        echo "Fichier absent ou vide : $manifest"
        exit 1
    fi

    echo "OK : $manifest"

done

echo
echo "=== 2. Verification du cluster ==="

retry_read get nodes
retry_read top nodes

retry_read get pod minio-0 -n "$NS"

retry_read get svc minio -n "$NS"

echo
echo "=== 3. Verification des prerequis ==="

retry_read get crd servicemonitors.monitoring.coreos.com

# Afficher uniquement les metadonnees du Secret.
retry_read get secret minio-prometheus-auth -n "$NS"

# Verifier la presence du jeton sans l'afficher.
retry_read get secret minio-prometheus-auth \
    -n "$NS" -o json |
python3 -c '
import json
import sys

data = json.load(sys.stdin)

if not data.get("data", {}).get("token"):
    raise SystemExit("ERREUR : cle token absente")

print("Cle token presente.")
'

# Verifier le selecteur et le port du Service existant.
retry_read get svc minio -n "$NS" -o json |
python3 -c '
import json
import sys

svc = json.load(sys.stdin)
spec = svc["spec"]

if spec.get("selector") != {"app": "minio"}:
    raise SystemExit("Selecteur MinIO inattendu.")

ports = spec.get("ports", [])

valid = any(
    p.get("name") == "s3"
    and p.get("port") == 9000
    and p.get("targetPort") == "s3"
    for p in ports
)

if not valid:
    raise SystemExit("Port MinIO inattendu.")

print("Selecteur et port MinIO valides.")
'

# Refuser la modification de ressources appartenant
# potentiellement a un autre membre du groupe.
for resource in \
    service/minio-metrics \
    servicemonitor/minio
do

    retry_read get "$resource" \
        -n "$NS" \
        --ignore-not-found -o json |
    python3 -c '
import json
import sys

raw = sys.stdin.read().strip()

if not raw:
    print("Ressource nouvelle : creation autorisee.")
    raise SystemExit(0)

data = json.loads(raw)
labels = data["metadata"].get("labels", {})

if labels.get("app.kubernetes.io/part-of") != "mlops-observability":
    raise SystemExit("ARRET : ressource existante non geree par notre supervision.")

print("Ressource existante geree par notre supervision.")
'

done

echo
echo "=== 4. Validation server-side dry-run ==="

for manifest in "${MANIFESTS[@]}"; do

    echo
    echo "Validation : $(basename "$manifest")"

    remote_k apply \
        --dry-run=server \
        --validate=strict \
        -f - < "$manifest"

done

if [[ "$MODE" == "--dry-run" ]]; then

    echo
    echo "=== VALIDATION DRY-RUN REUSSIE ==="
    echo "Aucune ressource Kubernetes modifiee."

    exit 0

fi

echo
echo "=== 5. Deploiement des ressources ==="

for manifest in "${MANIFESTS[@]}"; do

    remote_k apply \
        --validate=strict \
        -f - < "$manifest"

done

echo
echo "=== 6. Verification des ressources ==="

retry_read get svc minio-metrics \
    -n "$NS" --show-labels

retry_read get endpointslices \
    -n "$NS" \
    -l kubernetes.io/service-name=minio-metrics

retry_read get servicemonitor minio \
    -n "$NS" --show-labels

retry_read get pod minio-0 -n "$NS"

echo
echo "=== DEPLOIEMENT MINIO MONITORING TERMINE ==="
echo "Verifier les quatre cibles dans Prometheus."
