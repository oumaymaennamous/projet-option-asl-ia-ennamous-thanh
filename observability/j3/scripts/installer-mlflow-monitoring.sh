
#!/usr/bin/env bash

set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

MODE="${1:---dry-run}"

case "$MODE" in
    --dry-run|--apply)
        ;;
    *)
        echo "Usage : $0 [--dry-run|--apply]"
        exit 1
        ;;
esac

SSH=(
    ssh
    -i "$HOME/.ssh/mlops-j2"
    -o BatchMode=yes
    -o StrictHostKeyChecking=yes
    -o ConnectTimeout=10
    ubuntu@192.168.122.53
)

KUBECTL="sudo -n kubectl --request-timeout=30s"

FILES=(
    "monitoring/exporters/blackbox/configmap.yaml"
    "monitoring/exporters/blackbox/deployment.yaml"
    "monitoring/exporters/blackbox/service.yaml"
    "monitoring/mlflow/probe.yaml"
)

retry_read() {

    local attempt

    for attempt in 1 2 3 4 5; do

        if "${SSH[@]}" "$1"; then
            return 0
        fi

        echo "Tentative $attempt/5 echouee." >&2

        if [[ "$attempt" -lt 5 ]]; then
            sleep 10
        fi

    done

    return 1
}

echo "=== 1. VERIFICATION DES FICHIERS ==="

for file in "${FILES[@]}"; do

    if [[ ! -s "$BASE_DIR/$file" ]]; then
        echo "Fichier absent ou vide : $file"
        exit 1
    fi

    echo "[OK] $file"

done

echo
echo "=== 2. VERIFICATION DES PREREQUIS ==="

retry_read "$KUBECTL get namespace monitoring"

retry_read "$KUBECTL get namespace mlops"

retry_read "$KUBECTL get crd probes.monitoring.coreos.com"

retry_read "$KUBECTL get prometheus \
monitoring-kube-prometheus-prometheus -n monitoring"

retry_read "$KUBECTL get svc mlflow -n mlops"

echo
echo "=== 3. VERIFICATION DE LA PROPRIETE ==="

RESOURCES=(
    "configmap/mlops-blackbox-exporter"
    "deployment/mlops-blackbox-exporter"
    "service/mlops-blackbox-exporter"
    "probe/mlflow-health"
)

for resource in "${RESOURCES[@]}"; do

    existing="$(
        retry_read "$KUBECTL get $resource \
        -n monitoring --ignore-not-found -o json"
    )"

    if [[ -z "$existing" ]]; then
        echo "[NOUVEAU] $resource"
        continue
    fi

    owner="$(
        printf '%s' "$existing" |
        python3 -c '
import json
import sys

obj = json.load(sys.stdin)

print(
    obj["metadata"]
    .get("labels", {})
    .get("app.kubernetes.io/part-of", "")
)
'
    )"

    if [[ "$owner" != "mlops-observability" ]]; then

        echo "Ressource existante non geree par notre projet."
        echo "Operation refusee : $resource"
        exit 1

    fi

    echo "[EXISTANT] $resource : propriete validee"

done

echo
echo "=== 4. VALIDATION SERVER-SIDE DRY-RUN ==="

for file in "${FILES[@]}"; do

    echo "--- $file ---"

    "${SSH[@]}" \
        "$KUBECTL apply \
        --dry-run=server \
        --validate=strict \
        -f -" \
        < "$BASE_DIR/$file"

done

echo
echo "Validation Kubernetes reussie."

if [[ "$MODE" == "--dry-run" ]]; then

    echo "Mode validation : aucune ressource modifiee."
    exit 0

fi

echo
echo "=== 5. DEPLOIEMENT BLACKBOX EXPORTER ==="

# ConfigMap, Deployment et Service uniquement.

for file in "${FILES[@]:0:3}"; do

    echo "--- $file ---"

    "${SSH[@]}" \
        "$KUBECTL apply -f -" \
        < "$BASE_DIR/$file"

done

echo
echo "=== 6. VERIFICATION DU DEPLOYMENT ==="

"${SSH[@]}" \
    "sudo -n kubectl rollout status \
    deployment/mlops-blackbox-exporter \
    -n monitoring --timeout=300s"

echo
echo "=== 7. INSTALLATION DE LA PROBE MLFLOW ==="

"${SSH[@]}" \
    "$KUBECTL apply -f -" \
    < "$BASE_DIR/monitoring/mlflow/probe.yaml"

echo
echo "=== 8. VERIFICATION DES RESSOURCES ==="

retry_read "$KUBECTL get pods -n monitoring \
-l app.kubernetes.io/name=blackbox-exporter -o wide"

retry_read "$KUBECTL get svc mlops-blackbox-exporter \
-n monitoring"

retry_read "$KUBECTL get probe mlflow-health \
-n monitoring"

echo
echo "=== INSTALLATION TERMINEE ==="
echo "La validation des metriques reste a effectuer."
