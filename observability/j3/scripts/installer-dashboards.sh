
#!/usr/bin/env bash
# ============================================================
# Installation reproductible des dashboards Grafana.
#
# Usage :
#   ./scripts/installer-dashboards.sh --dry-run
#   ./scripts/installer-dashboards.sh --apply
#
# Les dashboards JSON sont automatiquement transformes
# en ConfigMaps detectees par le sidecar Grafana.
# ============================================================

set -Eeuo pipefail

SERVER_IP="${SERVER_IP:-192.168.122.53}"
SSH_USER="${SSH_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/mlops-j2}"

NAMESPACE="monitoring"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DASHBOARD_DIR="$ROOT_DIR/dashboards"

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

# Identifier les dashboards disponibles.
shopt -s nullglob
DASHBOARDS=("$DASHBOARD_DIR"/*.json)

if (( ${#DASHBOARDS[@]} == 0 )); then
    echo "ERREUR : aucun dashboard JSON disponible." >&2
    exit 1
fi

# Generer une ConfigMap localement.
# Aucun fichier temporaire n'est necessaire.
generate_configmap() {
    local file="$1"

    python3 - "$file" "$NAMESPACE" <<'PY'
import json
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
namespace = sys.argv[2]

content = path.read_text(encoding="utf-8")
dashboard = json.loads(content)

uid = dashboard.get("uid", "")
title = dashboard.get("title", "")

if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", uid):
    raise SystemExit("UID de dashboard invalide")

if not title or not isinstance(dashboard.get("panels"), list):
    raise SystemExit("Structure du dashboard invalide")

configmap = {
    "apiVersion": "v1",
    "kind": "ConfigMap",
    "metadata": {
        "name": f"dashboard-{uid}",
        "namespace": namespace,
        "labels": {
            "grafana_dashboard": "1",
            "app.kubernetes.io/part-of": "mlops-observability"
        }
    },
    "data": {
        f"{uid}.json": content
    }
}

print(json.dumps(configmap))
PY
}

echo "=== 1. Verification de Grafana ==="

remote_k --request-timeout=15s \
    get deployment monitoring-grafana \
    -n "$NAMESPACE"

echo "=== 2. Validation des dashboards ==="

for file in "${DASHBOARDS[@]}"; do

    echo "--- $(basename "$file") ---"

    generate_configmap "$file" |
        remote_k --request-timeout=30s \
            apply --dry-run=server -f -

done

echo "Validation des ConfigMaps reussie."

if [[ "$MODE" == "--dry-run" ]]; then
    echo "Mode validation : aucune ressource modifiee."
    exit 0
fi

echo "=== 3. Installation des dashboards ==="

for file in "${DASHBOARDS[@]}"; do

    generate_configmap "$file" |
        remote_k --request-timeout=30s \
            apply -f -

done

echo "=== 4. Verification des ConfigMaps ==="

remote_k --request-timeout=15s \
    get configmaps -n "$NAMESPACE" \
    -l 'grafana_dashboard=1,app.kubernetes.io/part-of=mlops-observability'

echo
echo "Installation des dashboards terminee."
echo "Verifier leur affichage dans Grafana."
