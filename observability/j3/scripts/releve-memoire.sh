#!/usr/bin/env bash
# Relève CPU/RAM des nœuds et des pods, horodaté, dans releves/.
set -euo pipefail

SERVER_IP="${SERVER_IP:-192.168.122.53}"
SSH_USER="${SSH_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/mlops-j2}"
LABEL="${1:?Usage : releve-memoire.sh <etiquette>}"

OUT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/releves"
mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/$(date +%Y%m%d-%H%M)-$LABEL.txt"

ssh -i "$SSH_KEY" -o BatchMode=yes "$SSH_USER@$SERVER_IP" \
  "sudo k3s kubectl top nodes; echo; sudo k3s kubectl top pods -A --sort-by=memory | head -25; echo; sudo k3s kubectl get pods -n monitoring" \
  | tee "$OUT"
