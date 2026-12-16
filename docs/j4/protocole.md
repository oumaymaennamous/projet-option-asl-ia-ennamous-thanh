# J4 — Protocole de mesures

## Contexte

Recherche d'hyperparamètres sur Telco Customer Churn pour confirmer ou
améliorer la baseline J3 (logreg `val_f1=0.6275`, rf `val_f1=0.6170`).
Protocole : **≥3 seeds, médiane + IQR, sélection sur validation, test
évalué une seule fois à la fin** (conforme R9).

## Contraintes cluster (relevé 15/12, cf. `docs/journal/2026-12-15.md`)

- **RAM libre par VM : 638–904 MiB.** Prometheus 888 Mi + Grafana 529 Mi
  consomment ~1.4 GiB. Marge faible (R1, R12 matérialisés).
- **Un Job à la fois** ; pas de parallélisme.
- `requests: 256Mi / limits: 640Mi / cpu: 500m` (à mesurer et ajuster).
- **`n_jobs=2`** obligatoire : `scikit-learn` voit les 4 cœurs du nœud, pas
  le `limit` conteneur → `--n-jobs 2` via CLI (ajouté dans `train.py` J4).
- **Exercise d'arrêt d'une VM : REPORTÉ** — les 2 VM restantes ne peuvent
  pas absorber les ~2.2 GiB de la VM arrêtée.
- `kubectl top pod` pendant le Job. Arrêt d'urgence si `available < 300 MiB`
  sur un nœud ou OOMKilled.

## Grille de recherche

### LogisticRegression (référence)

| Hyperparamètre | Valeurs | Défaut J3 |
|---|---|---|
| `C` | 0.1, 1.0, 10.0 | 1.0 |
| Seeds | 42, 123, 2026 | — |
| **Total** | **9 runs** | |

Fixes : `max_iter=1000`, `class_weight="balanced"`, preprocessing
`ColumnTransformer(StandardScaler + OneHotEncoder)`.

**Justification** : IQR=0.0000 en J3 → très peu de sensibilité au seed.
Seul `C` mérite exploration (3 valeurs suffisent pour documenter).

### RandomForest (recherche principale)

| Hyperparamètre | Valeurs | Défaut J3 |
|---|---|---|
| `max_depth` | 10, 15 | 10 |
| `min_samples_leaf` | 3, 5 | 5 |
| Seeds | 42, 123, 2026 | — |
| **Total** | **12 runs** | |

Fixes : `n_estimators=200`, `class_weight="balanced"`, `n_jobs=2`.

**Justification** : IQR=0.0018 en J3 → variance réelle, hyperparams à
explorer. Grille réduite (4 configs) pour rester sous le budget 45 min.

### Total

**21 runs**, ~25 min de calcul, **budget 45 min max**.

## Métriques

- **Validation** : `val_f1` (métrique de sélection), `val_recall`,
  `val_roc_auc` (métriques secondaires)
- **Agrégats** : médiane et IQR (q75 − q25) sur les 3 seeds, par config
- **Test** : évalué **une seule fois** sur le champion final (R9)

## Sélection

1. **Meilleure config par famille** = argmax médiane `val_f1` sur 3 seeds
2. **Champion** = meilleure famille sur `val_f1` médian
3. **Test** : mesuré une seule fois à la fin (R9)
4. **Comparaison vs J3** : logreg C=1.0 est la baseline J3 (`val_f1=0.6275`)

## Contraintes de mesure

- **Un seul Job à la fois.** `kubectl apply`, attendre `Completed`,
  mesurer `kubectl top pod`, capturer logs.
- **Arrêt d'urgence** : si `available < 300 MiB` sur un nœud ou OOMKilled,
  stopper la grille et documenter le run interrompu.
- **Reprise** : relancer le Job suivant si crash (MLflow garde les runs).
- **Pas de `nodeName`** dans les manifests (leçon du 23/11).
- **Expérience séparée** : `p4-churn` (ne pollue pas `p3-churn` de J3).
- **Nom du Job** : `mlops-grid-logreg-c<val>` ou `mlops-grid-rf-d<depth>-l<leaf>`.

## Livrables

| Fichier | Contenu |
|---|---|
| `docs/j4/protocole.md` | Ce document |
| `docs/jalons/preuves/protocole-j4.md` | Résultats agrégés (médiane, IQR par config) |
| `docs/jalons/preuves/j4-grille-complete.png` | Screenshot MLflow UI : grille 21 runs |
| `docs/jalons/preuves/j4-champion.png` | Screenshot champion final + justification |
| `docs/journal/2026-01-XX.md` | Journal des séances d'exécution |
| `scripts/j4/` | `job-training.yaml`, `grille.sh` |

## Limites connues

- **Une seule partition** (`split_seed=42`) — variance inter-split non mesurée
- **`n_jobs=2` max** — RandomForest limité, temps de calcul plus long
- **Pas de baseline non-tunée** — logreg C=1.0 = baseline J3 (référence)
- **Grille réduite** — pas d'exploration fine de `n_estimators` (fixe à 200)
- **Test évalué 1 fois** — cohérent avec R9, mais sélection finale sensible
  au bruit du split

## Calendrier

| Période | Action |
|---|---|
| 16-20/12 | Rédaction protocole, extensions `train.py`, `job-training.yaml`, `grille.sh` |
| 6-10/01 | Exécution grille 21 runs (séquentielle, 45 min max) |
| 13-17/01 | Analyse résultats, `protocole-j4.md` |
| 20-21/01 | Finalisation preuves, journal |
| 22/01 18h | Tag `j4` |