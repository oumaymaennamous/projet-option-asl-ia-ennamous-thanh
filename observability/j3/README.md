
# Observabilité de la plateforme MLOps — Jalon 3

**Projet :** Plateforme MLOps avec MLflow sur Kubernetes  
**Responsable :** Marwa Boumour  
**Jalon :** J3 — Décembre 2026

## 1. Objectif

Mettre en place une solution d'observabilité permettant de superviser
la disponibilité, les performances, la consommation des ressources
et la stabilité des composants de la plateforme MLOps.

La solution repose sur Prometheus, Grafana et Alertmanager, avec une
configuration adaptée aux contraintes matérielles du cluster K3s.

## 2. Socle d'observabilité

Déploiement de kube-prometheus-stack avec Helm dans le namespace
`monitoring`.

| Composant | Rôle |
|---|---|
| Prometheus | Collecte et stockage des métriques |
| Grafana | Visualisation et diagnostic |
| Alertmanager | Gestion et réception des alertes |
| Node Exporter | Supervision des ressources des nœuds |
| Kube State Metrics | Supervision des objets Kubernetes |
| Prometheus Operator | Gestion déclarative de la supervision |

La configuration du socle a été adaptée aux ressources disponibles :

- Définition des requests et limits CPU/mémoire.
- Intervalle de collecte et d'évaluation de 60 secondes.
- Rétention Prometheus configurée à 5 jours, limitée à 2 Go.
- Stockage Prometheus sur un PVC local-path de 3 Gio.
- Provisionnement automatique des dashboards Grafana.
- Configuration des ServiceMonitors, Probes et PrometheusRules.

## 3. Instrumentation des composants

| Composant | Solution | Indicateurs principaux |
|---|---|---|
| PostgreSQL | PostgreSQL Exporter | Disponibilité, connexions, cache, erreurs, stockage |
| MinIO | API Prometheus native | Santé, capacité, objets, trafic S3, erreurs disque |
| MLflow | Blackbox Exporter et métriques Kubernetes | Disponibilité HTTP, latence, CPU, mémoire, redémarrages |
| Jobs Kubernetes | Kube State Metrics et cAdvisor | État, durée, succès, échecs, CPU et mémoire |
| Infrastructure | Node Exporter, KSM et métriques API Kubernetes | CPU steal, PSI, mémoire, I/O, latences API, stabilité Longhorn |

La collecte PostgreSQL utilise un compte dédié disposant de droits
de supervision limités.

La collecte MinIO utilise un utilisateur dédié et une authentification
par token stocké dans un Secret Kubernetes.

MLflow est supervisé sans modification de son déploiement applicatif,
à travers une sonde HTTP vérifiant le code de réponse et son contenu.

## 4. Architecture de supervision

```mermaid
flowchart TD
    PG[PostgreSQL] --> PE[PostgreSQL Exporter]
    MINIO[MinIO] --> MM[API metriques MinIO]
    MLF[MLflow] --> BB[Blackbox Exporter]
    JOBS[Jobs Kubernetes] --> KSM[Kube State Metrics]
    K8S[Cluster K3s] --> NE[Node Exporter]
    K8S --> KM[Metriques Kubernetes et cAdvisor]

    PE --> P[Prometheus]
    MM --> P
    BB --> P
    KSM --> P
    NE --> P
    KM --> P

    P --> G[Grafana]
    P --> AM[Alertmanager]
```

## 5. Dashboards Grafana

Six dashboards personnalisés ont été développés et déployés.

| Dashboard | Objectif |
|---|---|
| MLOps - Global Overview | Vue synthétique de la plateforme |
| PostgreSQL | Supervision de la base de données |
| MinIO | Supervision du stockage des artefacts |
| MLflow | Disponibilité et ressources du serveur MLflow |
| Kubernetes Jobs | Supervision des tâches d'entraînement |
| MLOps - Cluster Diagnostics | Diagnostic des problèmes d'infrastructure |

Les dashboards sont générés sous forme de fichiers JSON et déployés
via des ConfigMaps Kubernetes.

Le dashboard global centralise les principaux indicateurs et permet
d'accéder directement aux dashboards spécialisés.

## 6. Alertes

32 règles d'alerte personnalisées ont été développées en complément
des 134 règles natives de kube-prometheus-stack.

| Périmètre | Nombre de règles |
|---|---:|
| PostgreSQL | 8 |
| MinIO | 7 |
| MLflow | 8 |
| Jobs Kubernetes | 2 |
| Infrastructure | 7 |
| **Total personnalisé** | **32** |
| **Total avec les règles natives** | **166** |

Les alertes couvrent notamment :

- Les pertes de disponibilité et de collecte.
- Les anomalies de consommation CPU et mémoire.
- Les problèmes de stockage.
- Les échecs des Jobs Kubernetes.
- Les redémarrages fréquents des composants Longhorn.
- Les problèmes intermittents de collecte de l'API Kubernetes.

Les seuils des alertes d'infrastructure ont été ajustés à partir
d'une analyse historique des métriques sur 24 heures.

Les 32 règles personnalisées sont chargées et évaluées correctement
par Prometheus.

## 7. Tests et validation

Des tests fonctionnels contrôlés ont été réalisés afin de vérifier
la chaîne de supervision et d'alerte.

| Composant | Scénario testé | Résultat |
|---|---|---|
| PostgreSQL | Simulation d'une perte de connexion SQL depuis l'exporter | Validé |
| MinIO | Interruption temporaire de la collecte d'un endpoint de métriques | Validé |
| MLflow | Réponse HTTP 200 avec un contenu non conforme | Validé |
| Jobs Kubernetes | Exécution d'un Job de test terminant en échec | Validé |

Pour chaque composant, le déclenchement de l'alerte, sa réception
dans Alertmanager et sa résolution ont été vérifiés.

Les services applicatifs ont été préservés pendant les tests.

Les alertes d'infrastructure ont été validées syntaxiquement et
déployées. Des déclenchements naturels en état Pending ont également
été observés pour la pression I/O et la consommation mémoire.

Aucune panne volontaire du cluster n'a été provoquée.

## 8. Diagnostic de l'infrastructure

La supervision mise en place a permis d'identifier plusieurs
problèmes affectant la stabilité du cluster :

- Contention CPU au niveau des machines virtuelles.
- Pression I/O intermittente.
- Faible marge mémoire sur k3s-server-2.
- Latences élevées et erreurs intermittentes de l'API Kubernetes.
- Latences des requêtes vers etcd.
- Redémarrages fréquents des composants Longhorn.

Ces observations renforcent l'hypothèse d'une contention des
ressources physiques, sans établir définitivement sa causalité.

Le dashboard Cluster Diagnostics permet de rapprocher ces différents
indicateurs afin de faciliter l'analyse des incidents.

## 9. Organisation du dossier

    observability-j3/
    ├── values.yaml
    ├── monitoring/
    │   ├── exporters/
    │   │   ├── postgres/
    │   │   └── blackbox/
    │   ├── minio/
    │   ├── mlflow/
    │   └── jobs/
    ├── alerts/
    │   ├── postgresql-rules.yaml
    │   ├── minio-rules.yaml
    │   ├── mlflow-rules.yaml
    │   ├── jobs-rules.yaml
    │   └── cluster-rules.yaml
    ├── dashboards/
    │   ├── postgresql.json
    │   ├── minio.json
    │   ├── mlflow.json
    │   ├── jobs.json
    │   ├── global.json
    │   └── cluster.json
    ├── scripts/
    |── tests/
    └── README.md

Le dossier `scripts/` contient les scripts de configuration,
d'installation, de génération des dashboards et de validation.

Les identifiants, mots de passe et tokens ne doivent pas être
versionnés dans Git.

## 10. Déploiement

Les scripts d'installation sont exécutés depuis la machine n2.

L'ordre de déploiement est le suivant :

1. Installation du socle kube-prometheus-stack.
2. Configuration des accès dédiés PostgreSQL et MinIO.
3. Installation des exporters et des ressources de collecte.
4. Installation du Blackbox Exporter et de la Probe MLflow.
5. Génération et déploiement des dashboards.
6. Déploiement des règles d'alerte.
7. Validation des cibles, métriques, dashboards et alertes.

Les scripts d'installation des dashboards et des alertes proposent
un dry-run avant l'application effective des ressources.

```bash
# Validation
./scripts/installer-dashboards.sh
./scripts/installer-alerts.sh

# Application
./scripts/installer-dashboards.sh --apply
./scripts/installer-alerts.sh --apply
```

## 11. Bilan du jalon 3

- Socle d'observabilité déployé avec Helm.
- Quatre composants MLOps instrumentés.
- Six dashboards personnalisés opérationnels.
- 32 règles d'alerte personnalisées opérationnelles.
- 166 règles d'alerte au total.
- Quatre tests fonctionnels validés.
- Diagnostic des problèmes de stabilité du cluster réalisé.
- Scripts et configurations de supervision centralisés.

### Limites actuelles

- La collecte centralisée des journaux n'est pas encore déployée.
- Les Jobs testés sont des Jobs synthétiques, et non de véritables
  entraînements ML.


## 12. Prochaines étapes — Jalon 4

- Évaluer les ressources disponibles avant le déploiement de Loki
  et Grafana Alloy.
- Centraliser les journaux des composants MLOps et du cluster.
- Intégrer les journaux aux dashboards Grafana existants.
- Superviser les véritables Jobs d'entraînement et d'optimisation
  des hyperparamètres.
- Réaliser des tests en conditions réelles.
- Mesurer les performances et le coût de la supervision.
- Ajuster les seuils d'alerte à partir des nouvelles mesures.
- Finaliser l'industrialisation et la documentation des scripts.

Le déploiement de Loki et Alloy a été différé en raison des
contraintes matérielles et des problèmes de stabilité observés,
sous réserve de validation de cette décision par l'encadrant.
