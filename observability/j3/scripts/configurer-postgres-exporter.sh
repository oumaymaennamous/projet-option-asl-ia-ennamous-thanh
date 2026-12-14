#!/usr/bin/env bash
# ============================================================
# Configuration securisee du compte PostgreSQL Exporter
#
# Projet : Plateforme MLOps - Observabilite
#
# Objectifs :
#   - Creer un utilisateur dedie au monitoring.
#   - Limiter ses privileges au role pg_monitor.
#   - Stocker les identifiants dans un Secret Kubernetes.
#   - Permettre la reexecution du script.
#
# Necessite l'autorisation du groupe avant execution.
# Ne modifie pas le StatefulSet PostgreSQL.
# ============================================================

set -Eeuo pipefail

# Ne jamais afficher les commandes contenant des secrets.
set +x

umask 077

# Configuration de la connexion SSH.
SERVER_IP="${SERVER_IP:-192.168.122.53}"
SSH_USER="${SSH_USER:-ubuntu}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/mlops-j2}"

# Verifier la presence de la cle SSH.
if [[ ! -r "$SSH_KEY" ]]; then
    echo "ERREUR : cle SSH absente ou inaccessible." >&2
    exit 1
fi

# Confirmation obligatoire avant toute modification.
echo "=== Configuration PostgreSQL Exporter ==="
echo "Ce script va creer ou configurer :"
echo "  - Le compte PostgreSQL postgres_exporter"
echo "  - Le Secret Kubernetes postgres-exporter-auth"
echo

read -r -p "Autorisations obtenues et ressources validees ? (oui/non) " CONFIRM

if [[ "$CONFIRM" != "oui" ]]; then
    echo "Operation annulee."
    exit 1
fi

# Execution sur le serveur Kubernetes.
ssh -T \
    -i "$SSH_KEY" \
    -o BatchMode=yes \
    -o ConnectTimeout=10 \
    -o StrictHostKeyChecking=yes \
    "$SSH_USER@$SERVER_IP" 'bash -s' <<'REMOTE'

set -Eeuo pipefail
set +x
umask 077

# Configuration PostgreSQL et Kubernetes.
NAMESPACE="mlops"
SECRET="postgres-exporter-auth"
USERNAME="postgres_exporter"
DATABASE="mlflow"
ADMIN_USER="mlflow"
POSTGRES_POD="postgres-0"

# Nettoyer les variables sensibles en fin d'execution.
cleanup() {
    unset PASSWORD
}

trap cleanup EXIT

# Fonction d'acces a Kubernetes.
k() {
    sudo k3s kubectl "$@"
}

# Reessayer uniquement les operations de lecture.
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

# ============================================================
# 1. Verification des prerequis
# ============================================================

echo "=== 1. Verification des prerequis ==="

command -v openssl >/dev/null
command -v base64 >/dev/null

retry k --request-timeout=15s get nodes

retry k --request-timeout=15s \
    get pod "$POSTGRES_POD" -n "$NAMESPACE"

# Verifier que le pod PostgreSQL est Ready.
k --request-timeout=40s wait \
    --for=condition=Ready \
    "pod/$POSTGRES_POD" \
    -n "$NAMESPACE" \
    --timeout=30s

# Verifier la connexion administrative.
k exec -n "$NAMESPACE" "$POSTGRES_POD" -- \
    psql -X -w \
    -U "$ADMIN_USER" \
    -d "$DATABASE" \
    -v ON_ERROR_STOP=1 \
    -c "SELECT current_database(), current_user;"

# ============================================================
# 2. Verification du Secret existant
# ============================================================

echo "=== 2. Verification du Secret ==="

# Une erreur API ne doit pas etre interpretee
# comme une absence du Secret.
SECRET_FOUND=$(retry k --request-timeout=15s \
    get secret "$SECRET" \
    -n "$NAMESPACE" \
    --ignore-not-found \
    -o name)

if [[ -n "$SECRET_FOUND" ]]; then

    echo "Secret existant detecte."

    # Recuperer uniquement les champs necessaires.
    EXISTING_USERNAME=$(retry k --request-timeout=15s \
        get secret "$SECRET" \
        -n "$NAMESPACE" \
        -o jsonpath='{.data.username}' | base64 -d)

    # Refuser un Secret associe a un autre utilisateur.
    if [[ "$EXISTING_USERNAME" != "$USERNAME" ]]; then
        echo "ERREUR : utilisateur du Secret inattendu." >&2
        exit 1
    fi

    # Conserver le mot de passe existant.
    PASSWORD=$(retry k --request-timeout=15s \
        get secret "$SECRET" \
        -n "$NAMESPACE" \
        -o jsonpath='{.data.password}' | base64 -d)

else

    echo "Aucun Secret existant."

    # Generer un mot de passe aleatoire de 256 bits.
    PASSWORD=$(openssl rand -hex 32)

fi

# Verifier le format sans afficher le mot de passe.
if [[ ! "$PASSWORD" =~ ^[a-f0-9]{64}$ ]]; then
    echo "ERREUR : format du mot de passe invalide." >&2
    exit 1
fi

# ============================================================
# 3. Verification du compte PostgreSQL
# ============================================================

echo "=== 3. Verification du compte PostgreSQL ==="

ROLE_EXISTS=$(k exec -n "$NAMESPACE" "$POSTGRES_POD" -- \
    psql -X -w -A -t \
    -U "$ADMIN_USER" \
    -d "$DATABASE" \
    -v ON_ERROR_STOP=1 \
    -c "
        SELECT EXISTS (
            SELECT 1
            FROM pg_roles
            WHERE rolname = 'postgres_exporter'
        );
    ")

# Ne pas remplacer les identifiants d'un compte existant
# si son Secret est absent.
if [[ "$ROLE_EXISTS" == "t" && -z "$SECRET_FOUND" ]]; then
    echo "ERREUR : compte existant sans Secret associe." >&2
    echo "Une verification manuelle est necessaire." >&2
    exit 1
fi

# ============================================================
# 4. Creation du Secret Kubernetes
# ============================================================

echo "=== 4. Configuration du Secret Kubernetes ==="

if [[ -z "$SECRET_FOUND" ]]; then

    # Transmettre les identifiants via stdin.
    # Aucun mot de passe dans les arguments de kubectl.
    printf 'username=%s\npassword=%s\n' \
        "$USERNAME" "$PASSWORD" |
        k --request-timeout=30s \
            create secret generic "$SECRET" \
            -n "$NAMESPACE" \
            --from-env-file=/dev/stdin

    echo "Secret cree."

else

    echo "Secret existant conserve."

fi

# ============================================================
# 5. Creation et limitation du compte PostgreSQL
# ============================================================

echo "=== 5. Configuration du role PostgreSQL ==="

k exec -i -n "$NAMESPACE" "$POSTGRES_POD" -- \
    psql -X -w \
    -U "$ADMIN_USER" \
    -d "$DATABASE" \
    -v ON_ERROR_STOP=1 <<'SQL'

BEGIN;

-- Creer le compte uniquement s'il n'existe pas.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'postgres_exporter'
    ) THEN
        CREATE ROLE postgres_exporter NOLOGIN;
    END IF;
END
$$;

-- Limiter les privileges administratifs.
ALTER ROLE postgres_exporter
    WITH INHERIT
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS;

-- Autoriser la lecture des statistiques PostgreSQL.
GRANT pg_monitor TO postgres_exporter;

-- Autoriser la connexion a la base MLflow.
GRANT CONNECT ON DATABASE mlflow TO postgres_exporter;

COMMIT;

SQL

# ============================================================
# 6. Configuration securisee du mot de passe
# ============================================================

echo "=== 6. Configuration du mot de passe ==="

# La commande psql \password calcule le verificateur
# du mot de passe cote client.
#
# Ne pas utiliser ALTER ROLE ... PASSWORD en clair.
# Ne pas utiliser kubectl exec -t pour cette operation.

printf '%s\n%s\n' "$PASSWORD" "$PASSWORD" |
    k exec -i -n "$NAMESPACE" "$POSTGRES_POD" -- \
        psql -X -w \
        -U "$ADMIN_USER" \
        -d "$DATABASE" \
        -v ON_ERROR_STOP=1 \
        -c "SET password_encryption = 'scram-sha-256';" \
        -c '\password postgres_exporter'

# Autoriser la connexion apres configuration du mot de passe.
k exec -n "$NAMESPACE" "$POSTGRES_POD" -- \
    psql -X -w \
    -U "$ADMIN_USER" \
    -d "$DATABASE" \
    -v ON_ERROR_STOP=1 \
    -c "ALTER ROLE postgres_exporter LOGIN;"

# Supprimer la variable sensible.
unset PASSWORD

# ============================================================
# 7. Verification finale des privileges
# ============================================================

echo "=== 7. Verification des privileges ==="

k exec -n "$NAMESPACE" "$POSTGRES_POD" -- \
    psql -X -w \
    -U "$ADMIN_USER" \
    -d "$DATABASE" \
    -v ON_ERROR_STOP=1 \
    -c "
    SELECT
        rolname,
        rolsuper,
        rolcreaterole,
        rolcreatedb,
        rolreplication,
        rolbypassrls,
        rolcanlogin,
        pg_has_role(
            rolname,
            'pg_monitor',
            'MEMBER'
        ) AS monitoring
    FROM pg_roles
    WHERE rolname = 'postgres_exporter';
    "

# Verifier automatiquement les privileges attendus.
ROLE_VALID=$(k exec -n "$NAMESPACE" "$POSTGRES_POD" -- \
    psql -X -w -A -t \
    -U "$ADMIN_USER" \
    -d "$DATABASE" \
    -v ON_ERROR_STOP=1 \
    -c "
    SELECT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'postgres_exporter'
          AND NOT rolsuper
          AND NOT rolcreaterole
          AND NOT rolcreatedb
          AND NOT rolreplication
          AND NOT rolbypassrls
          AND rolcanlogin
          AND pg_has_role(
              rolname,
              'pg_monitor',
              'MEMBER'
          )
    );
    ")

if [[ "$ROLE_VALID" != "t" ]]; then
    echo "ERREUR : privileges inattendus." >&2
    exit 1
fi

# ============================================================
# 8. Verification du Secret
# ============================================================

echo "=== 8. Verification du Secret Kubernetes ==="

retry k --request-timeout=15s \
    get secret "$SECRET" -n "$NAMESPACE"

echo
echo "============================================"
echo " Configuration PostgreSQL terminee."
echo " Compte : postgres_exporter"
echo " Role   : pg_monitor"
echo " Secret : postgres-exporter-auth"
echo " Aucun mot de passe affiche."
echo "============================================"

REMOTE
