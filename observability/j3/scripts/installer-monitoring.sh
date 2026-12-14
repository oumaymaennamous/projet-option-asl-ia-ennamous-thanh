#!/usr/bin/env bash
# Installe kube-prometheus-stack avec le values.yaml du dépôt.
#
# Usage :
#   chmod +x scripts/installer-monitoring.sh
#   bash scripts/installer-monitoring.sh
#
# Variables facultatives :
#   CHART_VERSION=94.1.0
#   SERVER_IP=192.168.122.53
#   SSH_USER=ubuntu
#   SSH_KEY=~/.ssh/mlops-j2

set -Eeuo pipefail

SERVER_IP="${SERVER_IP:-192.168.122.53}"
SSH_USER="${SSH_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/mlops-j2}"
CHART_VERSION="${CHART_VERSION:-94.1.0}"

RELEASE="monitoring"
NAMESPACE="monitoring"
REPO_NAME="prometheus-community"
REPO_URL="https://prometheus-community.github.io/helm-charts"

# Ancien volume Longhorn Prometheus : on bloque si des traces existent encore,
# afin de ne pas masquer un volume/PV qui nécessiterait une inspection.
OLD_PVC_ID="pvc-7d85d6c1-3325-4746-b839-084c323dd705"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VALUES_FILE="$ROOT_DIR/values.yaml"
REMOTE_VALUES="/tmp/monitoring-values.yaml"
REMOTE_RENDERED="/tmp/monitoring-rendered.yaml"

SSH_OPTS=(
  -i "$SSH_KEY"
  -o BatchMode=yes
  -o StrictHostKeyChecking=accept-new
)

die() {
  echo "ERREUR : $*" >&2
  exit 1
}

[[ -f "$VALUES_FILE" ]] || die "Fichier values.yaml introuvable : $VALUES_FILE"
[[ -f "$SSH_KEY" ]] || die "Clé SSH introuvable : $SSH_KEY"
command -v ssh >/dev/null 2>&1 || die "ssh n'est pas installé."
command -v scp >/dev/null 2>&1 || die "scp n'est pas installé."

# Exécute une commande distante avec le kubeconfig K3s.
remote() {
  local quoted_command
  printf -v quoted_command '%q' "$*"
  ssh "${SSH_OPTS[@]}" "$SSH_USER@$SERVER_IP" \
    "sudo env KUBECONFIG=/etc/rancher/k3s/k3s.yaml bash -lc $quoted_command"
}

echo "== 1. Vérification de l'accès au cluster =="
remote "kubectl get nodes -o wide"

echo
echo "== 2. Vérification du StorageClass local-path =="
remote "kubectl get storageclass local-path" \
  || die "Le StorageClass local-path n'existe pas. Vérifie la configuration K3s avant de continuer."

echo
echo "== 3. Vérification de l'ancien volume Prometheus =="
if remote "kubectl get pv $OLD_PVC_ID" >/dev/null 2>&1; then
  remote "kubectl get pv $OLD_PVC_ID -o wide" || true
  die "L'ancien PV Prometheus existe encore. Inspecte son état et sa reclaimPolicy avant une nouvelle installation."
fi

if remote "kubectl get volumes.longhorn.io -n longhorn-system $OLD_PVC_ID" >/dev/null 2>&1; then
  remote "kubectl get volumes.longhorn.io -n longhorn-system $OLD_PVC_ID" || true
  die "L'ancien volume Longhorn existe encore. Inspecte/supprime-le proprement avant de continuer."
fi

echo "Aucune trace de l'ancien PV/volume Prometheus détectée."

echo
echo "== 4. Copie du fichier values.yaml vers la VM =="
scp "${SSH_OPTS[@]}" "$VALUES_FILE" "$SSH_USER@$SERVER_IP:$REMOTE_VALUES"

echo
echo "== 5. Préparation du dépôt Helm =="
remote "helm repo add $REPO_NAME $REPO_URL --force-update"
remote "helm repo update"

echo
echo "== 6. Vérification de la version du chart =="
remote "helm show chart $REPO_NAME/kube-prometheus-stack --version $CHART_VERSION"

echo
echo "== 7. Rendu Helm avant installation =="
remote "helm template $RELEASE $REPO_NAME/kube-prometheus-stack \
  --version $CHART_VERSION \
  --namespace $NAMESPACE \
  -f $REMOTE_VALUES > $REMOTE_RENDERED"

# Vérifie les ressources principales du rendu Helm.
remote "grep -q '^kind: Prometheus$' $REMOTE_RENDERED" \
  || die "Le rendu Helm ne contient pas la ressource Prometheus."

remote "grep -q '^kind: Alertmanager$' $REMOTE_RENDERED" \
  || die "Le rendu Helm ne contient pas la ressource Alertmanager."

remote "grep -q 'kind: Deployment' $REMOTE_RENDERED" \
  || die "Le rendu Helm ne contient aucun Deployment."

remote "grep -q 'storageClassName: local-path' $REMOTE_RENDERED" \
  || die "Le rendu Helm ne configure pas le stockage local-path pour Prometheus."


echo "Rendu Helm valide."
echo "Composants et ressources principales détectés :"
remote "grep -E 'kind: (Prometheus|Alertmanager|Deployment|DaemonSet|StatefulSet)' $REMOTE_RENDERED | sort | uniq -c"

echo
echo "== 8. Installation de kube-prometheus-stack =="
remote "helm upgrade --install $RELEASE $REPO_NAME/kube-prometheus-stack \
  --namespace $NAMESPACE \
  --create-namespace \
  --version $CHART_VERSION \
  -f $REMOTE_VALUES \
  --atomic \
  --wait \
  --timeout 15m"

echo
echo "== 9. Vérification de la release =="
remote "helm list -n $NAMESPACE"

echo
echo "== 10. Vérification des pods =="
remote "kubectl get pods -n $NAMESPACE -o wide"

echo
echo "== 11. Vérification du PVC Prometheus =="
remote "kubectl get pvc -n $NAMESPACE"

echo
echo "Installation terminée. Vérifie ensuite CPU/RAM avec :"
echo "  sudo kubectl top nodes"
echo "  sudo kubectl top pods -n monitoring --containers"
