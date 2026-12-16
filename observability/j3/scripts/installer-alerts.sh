
#!/usr/bin/env bash
# ============================================================
# Installation reproductible des alertes Prometheus.
#
# Usage :
#   bash scripts/installer-alerts.sh --dry-run
#   bash scripts/installer-alerts.sh --apply
# ============================================================

set -Eeuo pipefail

SERVER_IP="${SERVER_IP:-192.168.122.53}"
SSH_USER="${SSH_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/mlops-j2}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ALERT_DIR="$ROOT_DIR/alerts"

MODE="${1:---dry-run}"

case "$MODE" in
    --dry-run|--apply) ;;
    *)
        echo "Usage : $0 [--dry-run|--apply]" >&2
        exit 1
        ;;
esac

SSH_OPTS=(
    -i "$SSH_KEY"
    -o BatchMode=yes
    -o ConnectTimeout=10
    -o StrictHostKeyChecking=yes
)

# Executer kubectl sur server-1.
remote_k() {
    ssh "${SSH_OPTS[@]}" "$SSH_USER@$SERVER_IP" \
        sudo k3s kubectl "$@"
}

# Reessayer les operations de lecture en cas
# d'indisponibilite temporaire de l'API Kubernetes.
retry_read() {

    local attempt

    for attempt in 1 2 3 4 5; do

        if "$@"; then
            return 0
        fi

        echo "Echec lecture : tentative $attempt/5" >&2

        if (( attempt < 5 )); then
            sleep 10
        fi

    done

    return 1
}

# Identifier les fichiers d'alertes disponibles.
shopt -s nullglob
RULES=("$ALERT_DIR"/*-rules.yaml)

if (( ${#RULES[@]} == 0 )); then
    echo "ERREUR : aucune regle YAML disponible." >&2
    exit 1
fi

echo "=== 1. Verification de la CRD ==="

retry_read remote_k --request-timeout=15s \
    get crd prometheusrules.monitoring.coreos.com

echo "=== 2. Verification de Prometheus ==="

retry_read remote_k --request-timeout=15s \
    get prometheus -n monitoring

echo "=== 3. Verification d'Alertmanager ==="

retry_read remote_k --request-timeout=15s \
    get alertmanager -n monitoring

echo "=== 4. Validation des manifestes ==="

for file in "${RULES[@]}"; do

    echo "--- $(basename "$file") ---"

    remote_k --request-timeout=30s \
        apply --dry-run=server -f - < "$file"

done

echo "Validation Kubernetes reussie."

if [[ "$MODE" == "--dry-run" ]]; then
    echo "Mode validation : aucune ressource modifiee."
    exit 0
fi

echo "=== 5. Installation des alertes ==="

for file in "${RULES[@]}"; do

    remote_k --request-timeout=30s \
        apply -f - < "$file"

done

echo "=== 6. Verification des ressources ==="

retry_read remote_k --request-timeout=15s \
    get prometheusrules -n monitoring \
    -l app.kubernetes.io/part-of=mlops-observability

echo
echo "Installation des regles terminee."
echo "Verifier leur chargement dans Prometheus."
