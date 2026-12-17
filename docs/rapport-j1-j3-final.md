# Rapport détaillé — Jalons J1 à J3

**Projet :** Plateforme MLOps avec MLflow sur Kubernetes — Sujet 4, Option ASL-IA, INSA Centre-Val de Loire  
**Équipe :** Oumayma Ennamous (infrastructure KVM/libvirt, automatisation), Thanh Tu Vo (Kubernetes, stockage, chaîne ML), Marwa Boumour (observabilité)  
**Période couverte :** 23 octobre 2026 → 15 décembre 2026 (jalons J1, J2, J3)  
**Date de rédaction :** 16 décembre 2026


---

## 1. Synthèse exécutive

| Jalon | Échéance | Résultat principal | Preuves phares | Tag Git |
|---|---|---|---|---|
| **J1 — Cadrage** | 06/11/2026 18 h | Architecture KVM/libvirt + 3 VM K3s, 4 ADR, registre de risques, planning et rôles, POC MLflow local (Housing + Churn) | `docs/architecture/architecture-v0.md`, ADR-000 à ADR-003, `docs/risques.md`, `docs/plan-travail.md`, captures POC MLflow et persistance locale (11 PNG), `ml/src/train.py` | `j1` (léger) → `95cdd9e` |
| **J2 — Socle** | 20/11/2026 18 h | 3 VM K3s `Ready` sur l'hôte `n2`, Longhorn v1.13.0, PostgreSQL 16 et MinIO déployés et persistants (recréation des pods vérifiée) ; scripts d'automatisation | `docs/journal/2026-11-10.md`, `docs/journal/2026-11-20.md`, `docs/jalons/preuves/persistance.md`, captures Headlamp, MinIO et terminal N2, `scripts/j2/` (21 fichiers) | `J2` (annoté, majuscule) → `973afa1` |
| **J3 — MLflow sur cluster, campagnes, observabilité** | 15/12/2026 18 h | MLflow 3.18.0 sur K3s (Helm, mode proxy, PostgreSQL + MinIO), campagne Telco Churn reproductible (12 runs), modèle `telco-churn` v2 avec alias `champion`, rechargement vérifié (`max_diff=0`), pile d'observabilité (Prometheus/Grafana/Alertmanager) intégrée sur `main` | `docs/jalons/preuves/mlflow.md`, `docs/jalons/preuves/experiments-j3.md`, captures J3, journaux 23/11, 25/11, 27/11, 14/12, 15/12, `scripts/j3/`, `observability/j3/` (41 fichiers) | `j3` (annoté) → `953c837`, posé le 14/12 à 10h17 (+0100) |

**Chiffres clés à retenir**

- **Cluster :** 3 VM Ubuntu Server 24.04.5 LTS (2 vCPU, 3 Gio RAM, 24 Gio disque chacune) sur l'hôte physique `n2` (Intel Core i3-6100T, 4 CPU logiques, VT-x/KVM, 15 Gio RAM).
- **Kubernetes :** K3s `v1.37.2+k3s1`, 3 serveurs `control-plane,etcd`, quorum etcd 2/3.
- **Stockage :** Longhorn `v1.13.0`, StorageClass `longhorn-3copies` (`numberOfReplicas: 3`, `Retain`), 3 réplicas par volume répartis sur les 3 VM.
- **MLflow :** `3.18.0`, chart Helm `3.18.0` (`oci://ghcr.io/mlflow/charts/mlflow`), image `ghcr.io/mlflow/mlflow:v3.18.0-full` digest `sha256:a8459ca08b1e8a...` ; pile ramenée à ~424–434 Mio après désactivation de l'exécuteur de tâches.
- **Campagne J3 :** 2 familles (`logreg`, `rf`) × 3 graines (42, 123, 2026) = 6 runs par campagne, **12 runs** dans `p3-churn` après rejeu. Médiane validation : logreg `val_f1=0,6275` (IQR 0,0000) ; rf `val_f1=0,6170` (IQR 0,0018). Test unique : `test_f1=0,6070`, `test_recall=0,7888`, `test_roc_auc=0,8348`.
- **Registre :** `telco-churn` v1 (23/11) puis v2 (27/11), alias `champion` sur la v2, description de justification stockée dans le registre.
- **Observabilité :** kube-prometheus-stack `94.1.0` dans le namespace `monitoring`, **6 tableaux de bord** (236 panneaux au total), **32 règles d'alerte personnalisées** (+ 134 règles natives = 166), 4 tests fonctionnels rapportés.

---

## 2. Jalon J1 — Cadrage (échéance 6 novembre 2026)

### 2.1 Objectif et organisation

Le 23 octobre 2026, la première séance pose le sujet et les rôles (`docs/journal/2026-10-23.md`) : Oumayma Ennamous, Thanh Tu Vo, rejoints par Marwa Boumour (mail du 23/10) pour le volet observabilité. La séance identifie les composants (K3s, MLflow, PostgreSQL, MinIO) et décide de ne pas commencer les extensions Streamlit/FastAPI avant J3.

La préparation documentaire du 4 novembre (`docs/journal/2026-11-04.md`) acte le passage à une architecture V3 : **KVM/libvirt + trois VM K3s + Longhorn**, en remplacement de la proposition OpenStack V2 conservée dans l'historique. Le POC MLflow local de Thanh Tu Vo est intégré.

### 2.2 Architecture retenue

Source : [`docs/architecture/architecture-v0.md`](architecture/architecture-v0.md) (schéma Mermaid versionné).

```mermaid
flowchart TD
    HOST["Hôte physique Ubuntu et KVM/libvirt"] --> VMS["3 VM Ubuntu · serveurs K3s et etcd"]
    VMS --> ML
    VMS --> PROM
    TRAIN["Jupyter puis Job Kubernetes"] -->|"Paramètres, métriques, modèles"| ML
    subgraph MLOPS["Namespace mlops"]
        ML["MLflow Tracking et Model Registry"]
        ML -->|"Métadonnées"| PG["PostgreSQL"]
        ML -->|"Artefacts et modèles"| S3["MinIO · mlflow-artifacts"]
        PG -->|"PVC dédié"| LH["Longhorn · 3 copies par volume"]
        S3 -->|"PVC dédié"| LH
    end
    subgraph MON["Namespace monitoring"]
        PROM["Prometheus"]
        PROM --> GRAF["Grafana · tableaux de bord"]
        PROM --> AM["Alertmanager · notifications"]
    end
    VMS -.->|"Métriques des nœuds et des pods"| PROM
    ML -.->|"Sonde de disponibilité"| PROM
    ML -->|"Version de modèle validée"| KS["KServe · extension après J3"]
    UI["Streamlit · extension après J3"] -->|"Requête de prédiction"| KS
```

Principes architecturaux :

- Trois VM serveurs K3s avec etcd embarqué : quorum 2/3, mais **disponibilité liée à l'hôte physique unique**.
- **PostgreSQL** = backend store des métadonnées MLflow ; **MinIO** = artifact store compatible S3 dans le bucket `mlflow-artifacts` ; **Longhorn** = réplication de chaque volume sur 3 nœuds.
- **Plan B stockage** : `local-path` si les ressources sont insuffisantes, avec perte de la reprise inter-nœuds documentée.
- **Observabilité** : Prometheus/Grafana/Alertmanager en socle ; Loki + Alloy conditionnels aux ressources.
- **Extensions après J3** : KServe et Streamlit pour l'exposition du modèle.

### 2.3 Décisions d'architecture (ADR)

| ADR | Décision retenue | Alternatives / plan B | Fichier |
|---|---|---|---|
| **ADR-000** | Ubuntu + QEMU/KVM + libvirt automatisé (cloud-init, libvirt) plutôt qu'OpenStack all-in-one | Autre machine compatible ou mode dégradé si KVM indisponible ; OpenStack seulement si besoin cloud et ressources suffisantes | [`ADR-000`](adr/ADR-000-socle-kvm-libvirt.md) |
| **ADR-001** | K3s à trois serveurs, etcd embarqué, pas de workers dédiés au départ | kubeadm si incompatibilité K3s bloquante ; un seul serveur si ressources insuffisantes, avec abandon explicite de la HA | [`ADR-001`](adr/ADR-001-k3s-vs-kubeadm.md) |
| **ADR-002** | PostgreSQL + MinIO en mode proxy, PVC 2 Gio en `longhorn-3copies` (`numberOfReplicas: 3`, anti-affinité, `Retain`), déploiement MLflow par chart Helm officiel | `local-path` + sauvegardes hors hôte ; SQLite sur PVC en repli temporaire ; artefacts sur PVC en dernier recours | [`ADR-002`](adr/ADR-002-stockage-mlflow.md) |
| **ADR-003** | Prometheus + Grafana + Alertmanager en socle ; Loki/Alloy collecte centralisée des logs, sous réserve de ressources | Mode réduit : Prometheus/Grafana seuls, cibles et rétention réduites, `kubectl logs` en attendant | [`ADR-003`](adr/ADR-003-observabilite.md) |

### 2.4 POC MLflow local (preuve de faisabilité avant J2/J3)

- Environnement : poste Windows, Python 3.12.10, venv `ml/.venv`, MLflow `3.18.0`, scikit-learn `1.5.2`. Versions figées dans [`versions.yaml`](../versions.yaml) et [`ml/requirements.txt`](../ml/requirements.txt).
- Script unique [`ml/src/train.py`](../ml/src/train.py) : deux jeux de données — **California Housing** (régression, `rmse`/`r2`) et **Telco Customer Churn** (classification, `f1`, `recall`, `roc_auc`).
- **Quatre runs** documentés dans l'ADR-002 : Housing RandomForest, Housing Ridge, Churn régression logistique, Churn RandomForest.
- Ces runs valident le suivi d'expériences MLflow en local (backend SQLite, artefacts locaux). Le stockage par fichiers de MLflow 3.x s'est révélé inutilisable, d'où le backend base de données ; contrainte notée dans l'ADR-002.

### 2.5 Risques, planning et rôles

- [`docs/risques.md`](risques.md) : registre **R1 à R20** (ressources, panne hôte, quorum, stockage, image MinIO, secrets, fuite de données, portabilité du modèle, versions, migration PostgreSQL, retard, non-validation, DNS, dataset, etc.).
- [`docs/plan-travail.md`](plan-travail.md) : rôles, suppléances et relectures croisées ; règles de travail (point de 15 min, règle des 3 h, aucun secret dans Git, jalon = tag + checklist avec preuves) ; jalons J1 → rendu final ; critères d'acceptation.

### 2.6 Preuves J1 versées

| Preuve | Ce qu'elle établit | Lien |
|---|---|---|
| Architecture générale + schéma Mermaid | Cible KVM/libvirt, 3 VM K3s, PostgreSQL/MinIO/Longhorn, monitoring, extensions | [`architecture-v0.md`](architecture/architecture-v0.md) |
| ADR-000, 001, 002, 003 | Comparaisons, décisions, plans B, vérifications attendues | [`docs/adr/`](adr/) |
| Registre des risques | 20 risques identifiés avec probabilité, impact, prévention, responsable | [`risques.md`](risques.md) |
| Plan de travail | Rôles, suppléances, règles, jalons et critères | [`plan-travail.md`](plan-travail.md) |
| Journaux 23/10 et 04/11 | Déroulement de la séance initiale et de la préparation documentaire | [`journal/2026-10-23.md`](journal/2026-10-23.md), [`journal/2026-11-04.md`](journal/2026-11-04.md) |
| Checklist J1 | Liste des livrables et des validations restantes | [`J1-checklist.md`](jalons/J1-checklist.md) |
| `versions.yaml` | Versions de référence testées (K3s, Longhorn, MLflow, Python, bibliothèques) | [`versions.yaml`](../versions.yaml) |
| `train.py` + requirements | Code d'entraînement et dépendances reproductibles | [`ml/src/train.py`](../ml/src/train.py), [`ml/requirements.txt`](../ml/requirements.txt) |
| Captures POC MLflow (Housing + Churn) | Runs, expériences et artefacts visibles dans l'interface MLflow locale | `docs/jalons/preuves/poc-*.png` |
| Tag `j1` | Gel du cadrage sur le commit `95cdd9e` | `git show j1` |

 
---

## 3. Jalon J2 — Socle KVM/libvirt, K3s, Longhorn, PostgreSQL et MinIO (échéance 20 novembre 2026)

### 3.1 Cible matérielle et VM

Relevé de la séance du 10/11 (`docs/journal/2026-11-10.md`) :

| Élément | Valeur observée |
|---|---|
| Hôte `n2` | Intel Core i3-6100T, 4 CPU logiques, VT-x et `/dev/kvm` disponibles, 15 Gio RAM, disque 465,8 Gio (87 Gio libres sur `/` en début de séance) |
| Hyperviseur | KVM/libvirt, réseau NAT `default` `192.168.122.0/24`, démarrage automatique |
| VM | 3 × Ubuntu Server 24.04.5 LTS, 2 vCPU, 3 Gio RAM, 24 Gio disque, cloud-init |

| VM | IPv4 réservée | MAC |
|---|---|---|
| `k3s-server-1` | `192.168.122.53` | `52:54:00:00:ef:17` |
| `k3s-server-2` | `192.168.122.70` | `52:54:00:b1:6f:7f` |
| `k3s-server-3` | `192.168.122.152` | `52:54:00:9a:d2:8e` |

Les réservations DHCP ont été vérifiées avec `virsh net-dumpxml default --inactive` et les trois accès SSH testés. Les incidents de séance (copier-coller incomplet, échec DNS de téléchargement de l'image cloud) ont été corrigés et le script relancé avec succès.

### 3.2 Cluster K3s

- Installation : `k3s-server-1` initialise etcd avec `--cluster-init` ; `k3s-server-2` et `k3s-server-3` rejoignent `192.168.122.53:6443` avec la même version.
- Résultat observé (`kubectl get nodes` rapporté au journal) :

```text
NAME           STATUS   ROLES                VERSION        INTERNAL-IP
k3s-server-1   Ready    control-plane,etcd   v1.37.2+k3s1   192.168.122.53
k3s-server-2   Ready    control-plane,etcd   v1.37.2+k3s1   192.168.122.70
k3s-server-3   Ready    control-plane,etcd   v1.37.2+k3s1   192.168.122.152
```

- Accès d'observation : **Headlamp** depuis un poste Windows via tunnel SSH vers l'API (`https://127.0.0.1:16443`). Kubeconfig, clés et jeton exclus du dépôt ; usage d'un kubeconfig administrateur temporaire à supprimer après usage.

### 3.3 Longhorn

- Longhorn `v1.13.0`, trois nœuds prêts et planifiables, StorageClass par défaut `longhorn` puis classe dédiée **`longhorn-3copies`** (`numberOfReplicas: 3`, anti-affinité, `Retain`, moteur V1 pour le test).
- Prérequis sur chaque VM : `open-iscsi` `2.1.9-3ubuntu5.5`, `iscsid` actif ; environ 20 Gio libres sur `/` par VM, 1,8–2,2 Gio de RAM disponible avant Longhorn.
- Test de volume `test-longhorn` (1 Gio) : écriture de `/data/preuve.txt`, suppression/recréation du pod de test, relecture de `Test J2 : donnees conservees` ; volume `healthy` avec **3 réplicas `running` sur les 3 VM**.

### 3.4 PostgreSQL

- Image `postgres:16`, StatefulSet `postgres` dans le namespace `mlops`, PVC `data-postgres-0` de 2 Gio en `longhorn-3copies`.
- Secret `postgres-auth` généré à l'exécution (`openssl rand`), hors dépôt.
- **Test du 10/11** : création de la table `preuve_j2` et insertion d'une ligne ; suppression du pod `postgres-0` ; recréation par le StatefulSet ; requête retournant `PostgreSQL : donnees conservees`.
- Test complémentaire automatisé le **20/11** : table `preuve_j2_20261120152649_36843`, suppression/recréation de `postgres-0`, relecture de `PostgreSQL J2 : donnees conservees`.

### 3.5 MinIO

**Contrainte rencontrée :** MinIO ne publie plus d'images Docker officielles (Docker Hub supprimé, `Dockerfile.release` HTTP 410, Dockerfile officiel en dépendance circulaire sur une image `latest` inexistante). Une image a donc été construite depuis les sources.

| Élément | Valeur |
|---|---|
| Source | `https://github.com/minio/minio`, tag `RELEASE.2025-10-15T17-29-55Z` |
| Méthode de build | `go install` du binaire au tag, image multi-étapes Podman (`golang:1.24-alpine` → `alpine:3.23`) sur `n2` |
| Image déployée | `localhost/minio-j2:2025-10-15`, importée dans le containerd des 3 VM (~153 Mo) |
| Digest cluster | `sha256:cdfb4432376519bce450409bb4e12660834a87e4d59e0b3678350ca951a5153b` (identique sur les 3 nœuds, 20/11) |
| Déploiement | StatefulSet `minio`, PVC `data-minio-0` 2 Gio `longhorn-3copies`, Secret `minio-secret` |
| Configuration | Bucket privé `mlflow-artifacts`, API S3 et console web |
| Limites documentées | Tag source fixé mais commit non vérifié ; images de base flottantes ; import manuel ; binaire affichant `DEVELOPMENT.GOGET`. Pour J5 : registre local `registry:2` ou CI et bases épinglées par digest |

Une variante WSL2 antérieure (commit `9e49d5e…`, base `alpine:3.22.8`, digest local `sha256:21074a10…`) a été testée uniquement en Docker local et archivée dans `docs/archive/minio-wsl2/` ; **elle ne doit pas être confondue** avec l'image déployée sur le cluster.

### 3.6 Preuves de persistance J2

| Date | Test | Résultat | Source |
|---|---|---|---|
| 10/11/2026 | PostgreSQL : table + ligne, suppression `postgres-0`, relecture | `PostgreSQL : donnees conservees` | [`persistance.md`](jalons/preuves/persistance.md), journal 10/11 |
| 10/11/2026 | Longhorn : pod `test-longhorn` supprimé/recréé, lecture `/data/preuve.txt` | `Test J2 : donnees conservees`, volume `healthy`, 3 réplicas | [`persistance.md`](jalons/preuves/persistance.md) |
| 19/11/2026 | MinIO local Docker : volume `minio-test-data`, conteneur supprimé/recréé | 7 fichiers `.xl.meta` et 7 objets S3 retrouvés (MLmodel, model.skops, etc.) | [`persistance.md`](jalons/preuves/persistance.md), captures `poc-minio-*.png` |
| 20/11/2026 | Script `verifier-persistance.sh --confirm-interruption` sur le cluster `n2` | PostgreSQL et MinIO : données relues après recréation des deux pods ; PVC `Bound` 2 Gio ; 3 volumes `healthy` à 3 réplicas | [`persistance.md`](jalons/preuves/persistance.md), [`j2-persistance-postgres-minio-2026-11-20.png`](jalons/preuves/j2-persistance-postgres-minio-2026-11-20.png) |

Le script du 20/11 n'a supprimé aucun PVC ni aucune donnée existante ; le pod client de test a été supprimé après vérification. La table et l'objet S3 de preuve sont conservés dans le cluster.

**Limite majeure partagée :** les 3 VM et les 3 réplicas Longhorn sont sur le **même hôte physique `n2`**. La réplication protège d'une panne de VM/nœud, **pas** d'une panne de l'hôte ou de disque. `Retain` n'est pas une sauvegarde.

### 3.7 Automatisation et manifestes J2

Le dossier [`scripts/j2/`](../scripts/j2/) contient 21 fichiers. Points clés :

| Fichier | Rôle |
|---|---|
| [`reconstruire-j2.sh`](../scripts/j2/reconstruire-j2.sh) | Orchestrateur de reconstruction depuis l'hôte Ubuntu (idempotent, refuse d'écraser données/Secrets existants) |
| [`preparer-hote.sh`](../scripts/j2/preparer-hote.sh) | Installation des dépendances de l'hôte (KVM, libvirt, cloud-image-utils, podman, etc.) |
| [`libvirt-default-network.xml`](../scripts/j2/libvirt-default-network.xml) | Réseau NAT `default` créé si absent |
| [`creer-vm.sh`](../scripts/j2/creer-vm.sh) | Création des VM Ubuntu Cloud avec cloud-init |
| [`reserver-ip.sh`](../scripts/j2/reserver-ip.sh) | Réservations DHCP pour les MAC des 3 VM |
| [`installer-k3s.sh`](../scripts/j2/installer-k3s.sh) | Installation K3s sur les trois serveurs |
| [`preparer-longhorn.sh`](../scripts/j2/preparer-longhorn.sh), [`installer-longhorn.sh`](../scripts/j2/installer-longhorn.sh) | Prérequis et installation Longhorn |
| [`longhorn-3copies.yaml`](../scripts/j2/longhorn-3copies.yaml), [`test-longhorn.yaml`](../scripts/j2/test-longhorn.yaml) | StorageClass 3 réplicas et volume de test |
| [`postgres.yaml`](../scripts/j2/postgres.yaml), [`minio.yaml`](../scripts/j2/minio.yaml) | Services et StatefulSets PostgreSQL et MinIO |
| [`build-minio.sh`](../scripts/j2/build-minio.sh), [`minio.Containerfile`](../scripts/j2/minio.Containerfile), [`import-minio.sh`](../scripts/j2/import-minio.sh) | Construction et import de l'image MinIO |
| [`deployer-services.sh`](../scripts/j2/deployer-services.sh) | Secrets et déploiement des deux services |
| [`test-s3.yaml`](../scripts/j2/test-s3.yaml), [`verifier-s3.py`](../scripts/j2/verifier-s3.py) | Client et test S3 |
| [`verifier-persistance.sh`](../scripts/j2/verifier-persistance.sh) | Test de persistance avec recréation des pods (confirmation requise) |
| [`README.md`](../scripts/j2/README.md), [`minio-j2.md`](../scripts/j2/minio-j2.md) | Procédures détaillées de reconstruction et de MinIO |

 

### 3.8 Captures J2

![J2 — nœuds K3s Ready dans Headlamp](jalons/preuves/j2-headlamp-noeuds.png)

![J2 — pods PostgreSQL et Longhorn dans Headlamp](jalons/preuves/j2-headlamp-pods.png)

![J2 — interface MinIO : bucket et objet de preuve](jalons/preuves/minio-interface.png)

![J2 — sortie terminal N2 : persistance PostgreSQL et MinIO après recréation](jalons/preuves/j2-persistance-postgres-minio-2026-11-20.png)

 
---

## 4. Jalon J3 — MLflow sur K3s, campagnes Telco Churn, registre et observabilité (échéance 15 décembre 2026)

### 4.1 Déploiement de MLflow 3.18.0 sur le cluster

Dates : 23/11 (déploiement et première campagne), 25/11 (vérifications), 27/11 (rejeu et v2), 14/12 (clôture), 15/12 (intégration observabilité et journal).

| Paramètre | Valeur |
|---|---|
| Chart Helm | `oci://ghcr.io/mlflow/charts/mlflow`, version `3.18.0` |
| Image serveur | `ghcr.io/mlflow/mlflow:v3.18.0-full`, digest `sha256:a8459ca08b1e8a0dc287b4e226d4f2338f56052d7e2d333a4aa5891be0670919` |
| Helm | `v3.22.1` (installé sur `k3s-server-1`, empreinte SHA-256 figée) |
| Namespace / release | `mlops` / `mlflow`, révision 2, statut `deployed` |
| Backend store | PostgreSQL 16, base `mlflow`, Secret `mlflow-db` dérivé de `postgres-auth` |
| Artifact store | MinIO `s3://mlflow-artifacts` (`http://minio:9000`), Secret `minio-secret`, **mode proxy** (`serve_artifacts`) |
| Ressources | `workers: 1`, `limits.memory: 768Mi` |
| Exécuteur de tâches | Désactivé : `MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false`, `MLFLOW_SERVER_JOB_ENABLE_PERIODIC_TASKS=false` |

Fichiers versionnés : [`scripts/j3/values-j3.yaml`](../scripts/j3/values-j3.yaml), [`scripts/j3/installer-mlflow.sh`](../scripts/j3/installer-mlflow.sh), [`scripts/j3/smoke-test.py`](../scripts/j3/smoke-test.py), [`scripts/j3/README.md`](../scripts/j3/README.md).

Le script d'installation vérifie la résolution DNS sur les 3 VM, installe Helm `v3.22.1`, crée le Secret `mlflow-db` s'il manque, valide en `--dry-run=server` puis exécute `helm upgrade --install --wait`.

### 4.2 Incident OOMKilled et résolution (R1)

- **Constat :** MLflow 3.18 démarre par défaut un exécuteur de tâches (`_job_runner` + 8 processus `huey_consumer`, ~155 Mio chacun), portant le pod à **836–1244 Mio** et provoquant des `OOMKilled` sur des nœuds de 3 Gio (~1 Gio disponible par VM après les autres composants).
- **Correctif :** désactivation de l'exécution de tâches par variables d'environnement (`MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false`, `MLFLOW_SERVER_JOB_ENABLE_PERIODIC_TASKS=false`), `workers: 1`, limite mémoire `768Mi`.
- **Résultat mesuré :** pod stable entre **424 et 443 Mio** et **3–5m CPU**, `RESTARTS: 0` sur la période observée (23/11 et 25/11).
- **Incident mémoire annexe (23/11) :** un pod de mesure épinglé par `nodeName` sur `k3s-server-3` avec une limite de 1800Mi a épuisé la RAM du nœud (22 Mio disponibles), provoquant un `NotReady` transitoire du nœud. Le quorum etcd 2/3 a été conservé, PostgreSQL et MinIO sont restés `Running`, le nœud a récupéré automatiquement. Règle retenue : pas de `nodeName`, pas de limite supérieure à la RAM libre.

### 4.3 Schéma PostgreSQL, smoke test et persistance de bout en bout

- **Schéma MLflow :** migration Alembic `f4a9b2c7d1e6`, **73 tables** dans le schéma public de la base `mlflow` (vérifié le 23/11).
- **Smoke test** (`scripts/j3/smoke-test.py`) : run `4acbe2600f854c29891f3c7ece519836` (écriture d'un paramètre `{'check': 'j3'}`, d'une métrique `{'value': 1.0}` et de l'artefact `smoke.txt`) ; artefact physiquement présent dans le volume de `minio-0` (fichier `.xl.meta`).
- **Test de résilience :** suppressions successives des pods `mlflow`, `postgres-0` puis `minio-0` ; à chaque étape, relecture réussie des paramètres, de la métrique et du contenu de `smoke.txt`.
- **Accès :** interface et API via double tunnel SSH + `kubectl port-forward` (`http://127.0.0.1:5000`) ; `GET /health` → HTTP **200**.
- **Appel intra-cluster (25/11) :** depuis un pod temporaire, `GET http://mlflow.mlops.svc.cluster.local:5000/health` → **HTTP 200** (pas de 403 « Invalid Host header », `--allowed-hosts` non nécessaire à ce stade). Non testé : nom court `mlflow` et appel de tracking réel depuis un pod (prévu J4).
- **Image sur les 3 nœuds :** `ghcr.io/mlflow/mlflow:v3.18.0-full` présente sur les 3 nœuds (pré-pull les 23 et 25/11, digest identique).

### 4.4 Dataset et protocole d'expérimentation (conforme R9)

| Paramètre | Valeur |
|---|---|
| Dataset | Telco Customer Churn |
| Source | `https://raw.githubusercontent.com/IBM/telco-customer-churn-on-icp4d/master/data/Telco-Customer-Churn.csv` |
| SHA-256 | `4cd901efab211ccb154051a93a1ab5e9298e37e8fd29bbf2c097da23cee36017` |
| Licence | Dépôt IBM sous Apache-2.0 (code pattern, archivé le 22/07/2024) ; **licence propre aux données non établie** — usage pédagogique, R20 non clos |
| Découpage | Stratifié **60 % train / 20 % validation / 20 % test**, `split_seed=42` |
| Graines d'entraînement | 42, 123, 2026 |
| Modèles | `logreg` : Pipeline `ColumnTransformer(StandardScaler + OneHotEncoder)` + `LogisticRegression` ; `rf` : Pipeline `ColumnTransformer` + `RandomForestClassifier(n_estimators=200, max_depth=10, min_samples_leaf=5, class_weight=balanced)` |

**Règles anti-fuite :**

1. Aucune sélection sur le jeu de test.
2. Famille gagnante = argmax de la **médiane de `val_f1`** sur les 3 graines.
3. Run champion = run médian de la famille retenue.
4. Évaluation sur le test **une seule fois par campagne**, sur le champion uniquement (2 campagnes : 23/11 et 27/11).
5. Prétraitement intégré à l'intérieur de la `Pipeline` sérialisée (`ColumnTransformer`), donc appliqué aux données brutes au rechargement (R10).

### 4.5 Résultats de la campagne `p3-churn`

#### Validation (3 graines)

**LogisticRegression** — médiane `val_f1 = 0,6275`, IQR `0,0000`, `val_recall = 0,7701`, `val_roc_auc = 0,8359` :

| Graine | val_f1 | val_recall | val_roc_auc |
|---|---|---|---|
| 42 | 0,6275 | 0,7701 | 0,8359 |
| 123 | 0,6275 | 0,7701 | 0,8359 |
| 2026 | 0,6275 | 0,7701 | 0,8359 |

**RandomForest** — médiane `val_f1 = 0,6170`, IQR `0,0018`, `val_recall = 0,6872` :

| Graine | val_f1 | val_recall |
|---|---|---|
| 42 | 0,6170 | 0,6872 |
| 123 | 0,6170 | 0,6872 |
| 2026 | 0,6135 | 0,6791 |

#### Évaluation sur test (une fois par campagne, champion `logreg`)

| Métrique | Valeur | Écart vs validation |
|---|---|---|
| `test_f1` | **0,6070** | −0,0205 (attendu, cohérent avec l'absence de fuite) |
| `test_recall` | **0,7888** | +0,0187 |
| `test_roc_auc` | **0,8348** | −0,0011 |

#### Modèle promu

- Expérience : `p3-churn` (12 runs au total : 6 du 23/11 + 6 du 27/11).
- Run champion : `EXP-J3-churn-logreg-seed123` (`59b0729f960944428dedb24bb1ae7025`) pour la v2.
- Modèle enregistré : **`telco-churn` version 2**, alias **`champion`**.
- Justification stockée dans la description du registre : famille `logreg` sélectionnée sur validation (médiane `val_f1=0.6275`, IQR `0.0000`, graines `[42, 123, 2026]`), run représentatif `EXP-J3-churn-logreg-seed123`, métriques de validation (`val_f1=0.6275`, `val_recall=0.7701`, `val_f1_thr_30=0.5854`, `val_f1_thr_50=0.6275`, `val_f1_thr_70=0.5795`) et évaluation test (`test_f1=0.6070`, `test_recall=0.7888`, `test_roc_auc=0.8348`).
- Version v1 (`988f9b535a714b3a936db5cc194258c0`, campagne du 23/11) conservée dans le registre **sans alias** ; l'alias `champion` a été déplacé sur la v2 le 27/11.
- **Vérification de rechargement** (`python src/train.py --verify-reload`) : chargement de `models:/telco-churn@champion` dans un processus neuf, prédictions identiques sur 20 lignes brutes, **`max_diff=0.00e+00`**, constaté le 23/11 (v1) et rejoué le 27/11 (v2), depuis le poste Windows via tunnel.

**Note technique MLflow 3.x :** à l'enregistrement, MLflow émet l'avertissement « no artifacts at artifact path 'model' » et enregistre via `models:/m-…` (mécanisme `logged_models` distinct des artefacts de run classiques). Fonctionnel, comme prouvé par le rechargement réussi.

### 4.6 Reproductibilité (rejeu du 27/11)

- Campagne rejouée à l'identique en ajoutant 6 runs dans `p3-churn` (commit `ed27aa8`, `train.py` identique à `HEAD`).
- Résultats **identiques run par run** entre le 23/11 et le 27/11 (mêmes `val_f1` : logreg 0,6275 ×3 ; rf 0,6170, 0,6170, 0,6135), même poste, même venv, même fichier de données (SHA-256 identique).
- Les 12 runs sont visibles dans la capture comparative `j3-experiments-comparison.png` ; le run v2 est visible dans `j3-champion-run.png`.
- **Portée :** reproductibilité vérifiée sur un seul poste et un seul venv ; le Job Kubernetes reproductible est prévu en J4.

### 4.7 Incidents, vérifications complémentaires et clôture (14/12 et 15/12)

- **Incident du 04/12 :** `unattended-upgrade` installe le noyau 6.8.0-151 ; les 3 VM redémarrent simultanément (arrêt propre de `k3s-server-3` puis redémarrage des 3 VM, autostart libvirt). Pendant la fenêtre de récupération de CoreDNS (~4 min), `mlflow` ne résout pas `postgres.mlops.svc.cluster.local` et redémarre **2 fois** (`OperationalError`). Rétabli automatiquement, sans perte de données. Cause : redémarrage non coordonné, **pas** OOM ni bug applicatif. Leçon : redémarrer un nœud à la fois et attendre CoreDNS `Ready` avant de tester MLflow.
- **Déplacement des pods :** après le redémarrage du 04/12, `postgres-0` et `minio-0` ont été replacés par le scheduler sur `k3s-server-1` ; les volumes Longhorn ont été réattachés automatiquement (`attached healthy`), sans perte de données. Les trois pods étaient sur `k3s-server-3` le 25/11.
- **Vérification depuis un poste Debian de la salle (14/12) :**
  - `GET /health` → `HTTP/1.1 200 OK` (serveur `uvicorn`), via double tunnel SSH + port-forward.
  - Registre : `aliases: {'champion': '2'}` ; v1 et v2 avec tags `val_f1=0.6275`, `test_f1=0.6070`.
  - Expériences : `p3-churn` avec 12 runs ; une expérience `p3-churn-repro` existe aussi (12 runs, dont des runs interrompus par des coupures de tunnel).
  - `mlflow.sklearn.load_model("models:/telco-churn@champion")` réussi depuis Debian (Python 3.13.5, mlflow 3.18.0, scikit-learn 1.5.2, numpy 1.26.4, pandas 2.2.3, skops 0.16.0), pipeline chargée `['preprocessor', 'model']`.
  - **Réserve :** la comparaison numérique `np.allclose` n'a pas été rejouée le 14/12 car les fichiers de référence `ml/data/verify_*` (exclus de Git) étaient sur le poste Windows indisponible. R10 reste ouvert sur ce point ; prévoir un stockage externe (MinIO ou équivalent) en J4.
- **DNS des VM :** configuration `/etc/netplan/60-dns.yaml` (`use-dns: false` IPv4/IPv6, `nameservers: 1.1.1.1`) appliquée et validée après redémarrage sur `k3s-server-2` (25/11). Le 14/12, `k3s-server-1` possède aussi `60-dns.yaml` ; `k3s-server-3` ne l'a pas (`resolvectl` → `192.168.122.1`, DNS libvirt) et porte un `reboot-required` depuis le 09/12. Le contournement `1.1.1.1` n'est pas strictement nécessaire pour `ghcr.io` (DNS libvirt fonctionne aussi) ; décision du plan DNS pérenne reportée à J4.
- **Ressources au 15/12 :** `free -m` → disponible 904 Mio (`server-1`), 638 Mio (`server-2`), 901 Mio (`server-3`) sur 2972 Mio ; `kubectl top nodes` → 2250 Mi (75 %), 2325 Mi (78 %), 2236 Mi (75 %), CPU 22–25 %. Principaux consommateurs : Prometheus 888 Mi, Grafana 529 Mi, MLflow 423 Mi, MinIO 103 Mi, PostgreSQL 35 Mi, Longhorn ≈ 650 Mi réparti. **Conséquence :** l'exercice d'arrêt d'une VM est reporté (les deux VM restantes ne peuvent pas absorber les ~2,2 Gio de la VM arrêtée) ; les Jobs J4 seront bornés et lancés un par un. R1/R12 restent ouverts.
- **Clôture J3 (14/12 et 15/12) :**
  - Fusion `thanhtu` → `main` au commit `953c837`.
  - Tag annoté `j3` (objet `b67ea38`) posé le **14/12 à 10:17:30 +0100** sur `953c837`, poussé sur `origin` ; vérifié par `git ls-remote --tags origin` (`refs/tags/j3 → b67ea388…`, `j3^{} → 953c837`). Échéance 15/12 18 h respectée.
  - Intégration de l'observabilité de Marwa (branche `mboumour`) dans `main` via la **PR #3** au commit `8ce8ba9` (15/12), **après le tag `j3`** ; les 41 fichiers sont dans `observability/j3/`. Le tag `j3` ne contient donc pas encore la pile d'observabilité.
  - Journaux des 14/12 et 15/12 rédigés et versionnés.

### 4.8 Observabilité J3 (Marwa Boumour)

Conformément à l'ADR-003 du J1, le J3 vise à **détecter, localiser et anticiper les anomalies** des services MLOps, des Jobs et du cluster. Le dimensionnement tient compte de trois VM de 3 Gio totalisant 6 vCPU sur un hôte de 4 CPU logiques.

#### 4.8.1 Architecture et dimensionnement du socle

Initiée le 27/11, l'installation du chart Helm `kube-prometheus-stack 94.1.0` (app v0.95.2, release `monitoring`) dans un namespace dédié privilégie une pile intégrée et reproductible plutôt que des installations indépendantes.

```mermaid
flowchart LR
    subgraph M["Namespace mlops"]
        PG["PostgreSQL"] --> PE["PostgreSQL Exporter"]
        MI["MinIO · API métriques native"]
        MF["MLflow · /health"]
        JB["Jobs Kubernetes"]
    end
    subgraph K["Cluster K3s"]
        CA["Kubelet / cAdvisor"]
        API["API Kubernetes"]
    end
    subgraph O["Namespace monitoring"]
        KSM["Kube State Metrics"]
        NE["Node Exporter"]
        SM["ServiceMonitor / Probe"]
        BB["Blackbox Exporter"]
        P["Prometheus"]
        G["Grafana · 6 dashboards"]
        A["Alertmanager"]
        SM --> P
        BB --> P
        P -->|"PromQL"| G
        P -->|"Alertes évaluées"| A
    end
    PE --> SM
    MI --> SM
    BB -.->|"Sonde HTTP"| MF
    JB -.->|"État des objets"| KSM
    JB -.->|"CPU / RAM des pods"| CA
    KSM --> P
    CA --> P
    NE --> P
    API --> P
```

*Figure — Architecture fonctionnelle de l'observabilité au J3.*

| Décision technique | Justification et compromis |
|---|---|
| Prometheus : 1 réplica, collecte et évaluation toutes les 60 s | Limiter la charge sur le CPU et le réseau ; résolution suffisante pour une supervision courante, mais moins adaptée aux événements très courts. |
| Rétention 5 jours / 2 GB, PVC `local-path` de 3 Gio | Borner le stockage des séries temporelles et éviter des écritures répliquées supplémentaires ; historique limité et absence de reprise transparente sur un autre nœud. |
| Prometheus : requests 200m/512Mi, limits 500m/1280Mi ; Grafana : requests 100m/128Mi, limits 500m/384Mi | Encadrer la consommation des principaux composants ; préférer leur répartition sur les nœuds 2 et 1 respectivement, sans imposer de placement fixe. |
| Grafana et Alertmanager : 1 réplica chacun ; Grafana sans PVC | Réduire l'empreinte du socle. Dashboards déclaratifs et reprovisionnables depuis les ConfigMaps ; pas de haute disponibilité de la pile de monitoring. |

Les valeurs Helm et manifestes de [`observability/j3/`](../observability/j3/) sont validés avant installation ; les pods et cibles Prometheus sont vérifiés après déploiement.

#### 4.8.2 Instrumentation, indicateurs et tableaux de bord

La collecte privilégie les métriques natives, complétées lorsque nécessaire par des exporters et Kubernetes. Elle distingue la santé du collecteur de celle du service.

| Composant | Choix de collecte et indicateurs utiles au diagnostic | Dashboard / panneaux | Alertes |
|---|---|---:|---:|
| PostgreSQL | Exporter avec compte SQL à droits limités. `up` vérifie la collecte, `pg_up` la connexion à la base ; connexions, transactions, cache, verrous, taille et PVC. | `postgresql.json` / 32 | 8 |
| MinIO | API Prometheus native, authentification par utilisateur dédié et token dans un Secret Kubernetes. Santé du cluster, disques, capacité, activité S3 et erreurs. | `minio.json` / 49 | 7 |
| MLflow | Blackbox Exporter : Probe HTTP sur `/health` toutes les 60 s avec contrôle du contenu de réponse. Distinction `up` / `probe_success`, durée de sonde, réplicas, CPU/RAM, redémarrages et OOMKilled via Kubernetes. | `mlflow.json` / 57 | 8 |
| Jobs d'entraînement | KSM pour les états et durées des Jobs ; cAdvisor pour les ressources des pods associés par `kube_pod_owner`. Collecte réutilisable pour les futurs entraînements exécutés en Jobs dans `mlops`. | `jobs.json` / 27 | 2 |
| Infrastructure | Node Exporter, KSM et API Kubernetes : CPU/RAM, PSI, CPU steal, stockage, redémarrages Longhorn et disponibilité de la collecte API. | `cluster.json` / 33 | 7 |
| Vue globale | Synthèse de la disponibilité des services, des Jobs, des ressources, des volumes et des alertes actives ; orientation vers le diagnostic détaillé. | `global.json` / 38 | — |
| **Total** | **6 dashboards personnalisés** | **236** | **32** |

Les générateurs Python, ConfigMaps et scripts `installer-dashboards.sh` / `installer-alerts.sh` permettent de reconstruire la supervision sans configuration manuelle. Après `--dry-run`, les requêtes sont validées auprès de Prometheus : 61/61 requêtes MLflow retournent des données finies, et les 19 requêtes Jobs s'exécutent sans erreur (5 sans données instantanées après la fin du Job).

![Vue globale des services et qualité de collecte](jalons/preuves/j3-obs-global.png)

*Figure OBS-1 — Vue globale du 14/12 : les trois services sont UP et les trois nœuds Ready, alors que seuls deux serveurs API sont collectés et une cible Prometheus est DOWN. Santé applicative et qualité de collecte sont ainsi distinguées.*

#### 4.8.3 Alerting et analyse de la contention

Les 32 règles PromQL personnalisées sont organisées dans cinq groupes (`postgresql`, `minio`, `mlflow`, `jobs`, `cluster`) : disponibilité, saturation, erreurs et stabilité. Au 14/12, l'API Prometheus confirme **5/5 groupes chargés, 32/32 règles saines**, sur 166 règles au total, incluant celles du chart.

Les seuils ont été éclairés par une analyse sur 24 h (289 mesures espacées de 5 min). Sur `k3s-server-2`, le 95e percentile (P95) de la pression CPU (PSI) atteint 23,22 % et celui de la RAM 90,35 % ; 35,29 % des points dépassent 85 % de RAM. Ces observations motivent le suivi de la contention CPU/I/O et du CPU steal, au-delà de l'utilisation CPU.

Exemples de seuils : CPU PSI > 25 %, CPU steal > 8 %, pression I/O > 10 %, RAM > 85 %, redémarrages Longhorn ≥ 5/15 min. Les durées de qualification distinguent `pending` et `firing`, pour limiter les alertes transitoires. Ces signaux indiquent une contention possible, sans prouver une cause racine unique.

![Diagnostic de la contention sur les trois nœuds](jalons/preuves/j3-obs-cluster.png)

*Figure OBS-2 — Diagnostic du 14/12 : CPU steal, pression CPU, mémoire et I/O permettent de rechercher une contention liée aux ressources partagées.*

#### 4.8.4 Validation par scénarios contrôlés

Quatre tests contrôlés vérifient la détection des symptômes sans provoquer de panne générale. Les preuves ci-dessous documentent les états observés dans Grafana et les sorties des scripts versionnés dans `observability/j3/tests/`.

| Scénario simulé | Signal ou critère de validation | Script |
|---|---|---|
| PostgreSQL : perte de connexion SQL depuis l'exporter | `pg_up` passe à 0 alors que l'exporter peut rester joignable (`up=1`) ; alerte `MLOpsPostgresDown`. Ce test cible la connectivité SQL, non une panne physique de la base. | `tester-postgres-down.sh` |
| MinIO : interruption temporaire de la collecte d'un endpoint | Détection de la perte de métriques (`MLOpsMinioMetricsUnavailable`) ; distinction entre perte d'observabilité et panne réelle du service S3. | `tester-minio-metrics.py` |
| MLflow : sonde temporairement dirigée vers `/version` | HTTP 200 mais contenu invalide pour la sonde de santé ; `probe_success=0`, alerte `MLOpsMlflowHealthProbeFailed`. Validation plus robuste qu'un simple contrôle du code HTTP. | `tester-mlflow-health.py` |
| Jobs : comparaison d'un Job synthétique réussi et d'un Job en échec volontaire | États Complete/Failed, durée et ressources du Job réussi ; alerte `MLOpsJobFailed` pour le Job échoué. | `tester-job-failure.py` |

Le 14/12, le Job réussi dure 299 s et ses métriques CPU/RAM sont retrouvées historiquement. Pour le Job échoué, l'alerte passe à `firing` dans Prometheus et `active` dans Alertmanager, puis disparaît des deux API après nettoyage. Récepteur `null` : la réception est vérifiée, pas la notification externe.

**Preuves visuelles des tests.** Les figures regroupent des extraits de captures originales du J3, pris à des instants successifs des tests ; aucune valeur n’a été reconstituée.

![PostgreSQL : perte de connexion SQL et déclenchement de l’alerte](jalons/preuves/j3-obs-test-postgresql.png)

*Figure OBS-3 — 05/12 — L’exporter reste joignable (`up=1`) mais la connexion SQL échoue (`pg_up=0`). L’alerte passe de pending à firing ; Alertmanager reçoit une alerte.*

![MinIO : collecte dégradée alors que le service reste disponible](jalons/preuves/j3-obs-test-minio.png)

*Figure OBS-4 — 12/12 — Trois endpoints sur quatre restent collectés ; MinIO reste UP et ready. L’alerte de collecte passe de pending à firing et est reçue par Alertmanager.*

![MLflow : échec de la sonde malgré un code HTTP 200](jalons/preuves/j3-obs-test-mlflow.png)

*Figure OBS-5 — 12/12 — Le HTTP 200 et le réplica disponible ne suffisent pas : la sonde échoue sur le contenu attendu et la règle dédiée apparaît en firing.*

![Jobs Kubernetes : réussite, échec et alerte](jalons/preuves/j3-obs-test-jobs.png)

*Figure OBS-6 — 14/12 — Un Job synthétique réussi et un Job échoué sont distingués ; pour ce dernier, l’alerte évolue de pending à firing, puis Alertmanager en reçoit une.*

#### 4.8.5 Bilan, limites et décisions pour la suite

Le J3 livre une supervision reproductible dont les indicateurs et alertes répondent à des scénarios de défaillance identifiés.

- La sonde MLflow vérifie la disponibilité HTTP ; elle ne mesure pas les performances internes du Tracking Server ni le succès de toutes les opérations de tracking.
- Les Jobs de validation sont synthétiques : aucune validation d'un véritable entraînement Kubernetes ni mesure de performance sous cette charge n'est revendiquée au J3.
- Des états `pending` d'infrastructure sont observés naturellement. Aucune panne volontaire de VM : les relevés du 15/12 (Prometheus ~888 Mio, Grafana ~529 Mio) justifient des tests prudents et un suivi du coût de la supervision.
- À la clôture du J3, les journaux restent accessibles via `kubectl logs` ; Loki/Alloy, la corrélation métriques-journaux, les tests réels et les mesures de performance sont réservés au J4.
- Sources intégrées à `main` via PR #3 (`8ce8ba9`, 15/12), après le tag `j3`. Les six figures OBS-1 à OBS-6 sont référencées dans ce rapport et sont à verser dans `docs/jalons/preuves/` ; l’inventaire initial des preuves est conservé.

### 4.9 Preuves et captures J3

| Preuve | Ce qu'elle établit | Lien |
|---|---|---|
| `preuves/mlflow.md` | Déploiement, schéma, smoke test, persistance, rechargement, versions, limites | [`mlflow.md`](jalons/preuves/mlflow.md) |
| `preuves/experiments-j3.md` | Protocole, résultats validation/test, sélection champion, justification, rejeu | [`experiments-j3.md`](jalons/preuves/experiments-j3.md) |
| Journal 23/11 | Déploiement, OOMKilled, 6 runs, promotion v1 | [`journal/2026-11-23.md`](journal/2026-11-23.md) |
| Journal 25/11 | Appel intra-cluster 200, image sur 3 nœuds, DNS `server-2`, reboot contrôlé | [`journal/2026-11-25.md`](journal/2026-11-25.md) |
| Journal 27/11 | Rejeu campagne, v2, rechargement | [`journal/2026-11-27.md`](journal/2026-11-27.md) |
| Journal 14/12 | Incident 04/12, déplacement pods, vérification Debian, clôture | [`journal/2026-12-14.md`](journal/2026-12-14.md) |
| Journal 15/12 | Tag `j3`, PR #3 observabilité, relevés ressources | [`journal/2026-12-15.md`](journal/2026-12-15.md) |
| `scripts/j3/` | Chart values, installateur, smoke test, README | [`scripts/j3/README.md`](../scripts/j3/README.md) |
| `observability/j3/` | 41 fichiers : valeurs, alertes, dashboards, scripts, tests | [`observability/j3/README.md`](../observability/j3/README.md) |
| `ml/src/train.py` | Pipeline, split, sélection, promotion, vérification de rechargement | [`ml/src/train.py`](../ml/src/train.py) |
| Tag `j3` | Gel du jalon sur `953c837`, le 14/12 à 10:17 | `git show j3` |

**Captures de la campagne et du registre :**

![J3 — expérience p3-churn : 12 runs comparés](jalons/preuves/j3-experiments-comparison.png)

![J3 — run champion v2](jalons/preuves/j3-champion-run.png)

![J3 — registre telco-churn : v1 sans alias, v2 avec alias champion](jalons/preuves/j3-registry.png)

![J3 — détail de la version 2 du modèle](jalons/preuves/j3-registry-version.png)

**Captures historiques de la campagne initiale (v1, 23/11) :**

![J3 — expérience p3-churn au 23/11](jalons/preuves/j3-mlflow-experiment-churn.png)

![J3 — run v1](jalons/preuves/j3-mlflow-run-champion.png)

![J3 — registre au 23/11 (v1 champion)](jalons/preuves/j3-mlflow-registry-champion.png)

> Deux états du registre sont conservés pour traçabilité : v1 (23/11) et v2 (27/11, état actuel). Seule la v2 porte l'alias `champion` depuis le 27/11.

 

## 5. Vue d'ensemble des preuves

### 5.1 Inventaire des preuves directes

| Catégorie | Fichiers / emplacement | Nombre | Ce que cela prouve |
|---|---|---|---|
| Cadrage J1 | `docs/architecture/architecture-v0.md`, `docs/adr/ADR-000..003`, `docs/risques.md`, `docs/plan-travail.md` | 7 documents | Architecture, décisions, risques, organisation |
| Checklists | `docs/jalons/J1-checklist.md`, `J2-checklist.md`, `J3-checklist.md` | 3 | État des livrables et des points ouverts |
| Journaux | `docs/journal/2026-10-23.md` → `2026-12-15.md` | 9 | Chronologie, incidents, décisions de séance |
| Preuves rédigées | `docs/jalons/preuves/mlflow.md`, `experiments-j3.md`, `persistance.md` | 3 | Synthèse structurée des résultats et limites |
| Captures | `docs/jalons/preuves/*.png` | 23 | POC MLflow, Headlamp, MinIO, persistance J2, campagne et registre J3 |
| Code ML | `ml/src/train.py`, `ml/requirements*.txt`, `ml/README.md` | 4 | Pipeline, entraînement, sélection, vérification |
| Scripts J2 | `scripts/j2/` | 21 fichiers | VM, K3s, Longhorn, PostgreSQL, MinIO, persistance |
| Scripts J3 | `scripts/j3/` | 4 fichiers | Helm values, installateur MLflow, smoke test, procédure |
| Observabilité | `observability/j3/` | 41 fichiers | Valeurs, 5 fichiers de règles (32 alertes), 6 dashboards, scripts, 4 tests |
| Versions | `versions.yaml` | 1 | Versions figées et vérifiées |
| Git | Tags `j1`, `J2`, `j3` ; commits cités | 3 tags | Gel des jalons (voir §1.3 pour les réserves) |

 