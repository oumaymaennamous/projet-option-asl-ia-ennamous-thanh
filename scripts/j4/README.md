# Jobs et CI — Jalon J4

Ce dossier contient les manifestes Kubernetes du J4 et le script de grille.
La CI (`.github/workflows/ci-j4.yml`) construit et publie l'image d'entraînement sur GHCR.

## Contenu

| Fichier | Rôle |
|---|---|
| `../../.github/workflows/ci-j4.yml` | CI : compilation Python, validation kubeconform, build image, contrôle non-root, smoke test, push GHCR sur `main`. |
| `../../ml/Dockerfile` | Image d'entraînement (`python:3.12.10-slim`, utilisateur non-root 10001, dataset Telco Churn mis en cache). |
| `job-training.yaml` | Template de Job pour la grille d'hyperparamètres (substitution `__JOB_NAME__` / `__ARGS__` par `grille.sh`). |
| `job-smoke.yaml` | Job de fumée : écrit un run et un artefact dans MLflow. |
| `job-echec-controle.yaml` | Job d'échec volontaire (argument invalide) pour valider `MLOpsJobFailed` et sa réception Alertmanager. |
| `grille.sh` | Lance la grille 21 runs (7 configurations × 3 graines : `logreg`, `rf`), en local (`--local`) ou sur le cluster. |

## Image

L'image est construite et poussée par la CI sur `main` vers :

```text
ghcr.io/oumaymaennamous/mlops-training-j4:j4
ghcr.io/oumaymaennamous/mlops-training-j4:<sha-du-commit>
```

- Une **Pull Request** exécute validation + build + smoke test, **sans publier** l'image.
- Un **push sur `main`** (ou `workflow_dispatch` sur `main`) publie l'image.
- Les manifestes épinglent le digest `sha256:25a0007f…e41f1` dans `versions.yaml` (`j4.training_image`).

**Accès au registre (méthode retenue : paquet privé)** : le paquet GHCR reste privé.
Créer un **PAT classique limité au scope `read:packages`** (expiration courte), puis un
Secret Kubernetes non versionné dans `mlops` ; les manifests le référencent via
`imagePullSecrets: [{name: ghcr-pull}]` :

```bash
sudo -n k3s kubectl -n mlops create secret docker-registry ghcr-pull \
  --docker-server=ghcr.io \
  --docker-username=oumaymaennamous \
  --docker-password="<PAT read:packages>"
```

Ne jamais committer ce Secret ni le PAT. Alternative encore plus restrictive : pré-tirer
l'image sur les 3 nœuds avec un jeton temporaire puis supprimer le jeton (plan B :
`docker save` / `ctr images import`).

Build local (sans cluster) :

```bash
docker build --build-arg GIT_COMMIT=$(git rev-parse HEAD) -t mlops-training-j4:local ml/
docker run --rm mlops-training-j4:local src/train.py --help
```

## Lancement sur le cluster (depuis `n2`, via `k3s-server-1`)

```bash
# Vérifier qu'aucun Job J4 n'est déjà actif et que le cluster est stable
sudo -n k3s kubectl -n mlops get jobs,pods
sudo -n k3s kubectl get nodes

# Grille 21 runs (un seul Job à la fois, ~45 min max)
bash scripts/j4/grille.sh

# Échec contrôlé (valide MLOpsJobFailed avant de supprimer le Job)
JOB=$(sudo -n k3s kubectl -n mlops create -f scripts/j4/job-echec-controle.yaml -o name)
echo "$JOB"
sudo -n k3s kubectl -n mlops describe "$JOB" > "/tmp/${JOB#job.batch/}-describe.txt"
sudo -n k3s kubectl -n mlops logs "$JOB" > "/tmp/${JOB#job.batch/}.log" || true
```

Après chaque Job : collecter logs, `describe`, métriques Prometheus, puis supprimer le Job
(`kubectl -n mlops delete job <nom> --wait=true`) pour limiter la charge etcd/API.

## Sécurité et bonnes pratiques

- Aucun secret dans Git : les manifestes utilisent les Secrets Kubernetes existants.
- Un seul Job lourd à la fois, `n_jobs=2` borné dans `grille.sh`.
- Pas de `nodeSelector`/`nodeName` : le scheduler choisit le nœud.
- Ne pas exécuter `--promote` ni modifier le registre MLflow pendant la campagne :
  `@champion` reste la v2 J3.
- Les Jobs sont supprimés après collecte (`ttlSecondsAfterFinished` n'est qu'un filet).
