#!/usr/bin/env bash
# Installe PostgreSQL Exporter et son ServiceMonitor.
# Ne modifie pas le StatefulSet PostgreSQL.
# Par defaut, effectue uniquement une validation dry-run.
# Utiliser --apply uniquement apres autorisation.

set -Eeuo pipefail

SERVER_IP="${SERVER_IP:-192.168.122.53}"
SSH_USER="${SSH_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/mlops-j2}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFEST_DIR="$ROOT_DIR/monitoring/exporters/postgres"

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
)

# Verifier les fichiers necessaires.
for file in deployment.yaml service.yaml servicemonitor.yaml; do
    if [[ ! -s "$MANIFEST_DIR/$file" ]]; then
        echo "ERREUR : fichier absent ou vide : $file" >&2
        exit 1
    fi
done

# Executer kubectl sur server-1.
remote_k() {
    ssh "${SSH_OPTS[@]}" "$SSH_USER@$SERVER_IP" \
        sudo k3s kubectl "$@"
}

# Reessayer les commandes de lecture en cas d'erreur API.
retry() {
    local attempt

    for attempt in 1 2 3 4 5; do
        if "$@"; then
            return 0
        fi

        if (( attempt < 5 )); then
            sleep 10
        fi
    done

    return 1
}

echo "=== 1. Verification du cluster ==="

retry remote_k --request-timeout=15s get nodes

echo "=== 2. Verification des ressources ==="

retry remote_k --request-timeout=15s top nodes

echo "=== 3. Verification du Service PostgreSQL ==="

retry remote_k --request-timeout=15s \
    get svc postgres -n mlops

echo "=== 4. Validation des manifestes ==="

for file in deployment.yaml service.yaml servicemonitor.yaml; do
    echo "--- $file ---"

    remote_k --request-timeout=30s \
        apply --dry-run=server -f - \
        < "$MANIFEST_DIR/$file"
done

echo "Validation des manifestes reussie."

# Aucun deploiement en mode dry-run.
if [[ "$MODE" == "--dry-run" ]]; then
    echo "Mode validation : aucune ressource creee."
    exit 0
fi

echo "=== 5. Verification du Secret ==="

retry remote_k --request-timeout=15s \
    get secret postgres-exporter-auth -n mlops

echo "=== 6. Confirmation du deploiement ==="

read -r -p "Autorisations obtenues et ressources validees ? (oui/non) " CONFIRM

if [[ "$CONFIRM" != "oui" ]]; then
    echo "Deploiement annule."
    exit 1
fi

echo "=== 7. Deploiement ==="

for file in deployment.yaml service.yaml servicemonitor.yaml; do
    remote_k --request-timeout=30s \
        apply -f - < "$MANIFEST_DIR/$file"
done

echo "=== 8. Verification du Deployment ==="

remote_k rollout status deployment/postgres-exporter \
    -n mlops --timeout=180s

echo "=== 9. Verification des ressources ==="

remote_k get deployment,svc,servicemonitor \
    postgres-exporter -n mlops

remote_k get pods -n mlops -l app=postgres-exporter -o wide

echo "Installation terminee."
echo "Verifier ensuite la cible Prometheus et pg_up."
