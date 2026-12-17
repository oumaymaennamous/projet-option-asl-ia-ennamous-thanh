# Preuves J4 — Protocole et résultats de la grille d'hyperparamètres

## 1. Contexte et paramètres
- **Objectif :** automatiser l'entraînement via des Jobs Kubernetes (`scripts/j4/job-training.yaml`), exécuter une grille d'hyperparamètres reproductible et comparer les résultats locaux vs cluster.
- **Jeu de données :** Telco Customer Churn (`telco_churn.csv` embarqué dans l'image `mlops-train:j4-dev`).
- **Découpage :** stratifié 60/20/20 (`split_seed=42`, identique J3).
- **Graines aléatoires :** 3 seeds (`42`, `123`, `2026`) → 7 configurations × 3 seeds = **21 runs**.
- **Contraintes cluster :** `requests: 256Mi`, `limits: 640Mi`, `--n-jobs 2`, exécution séquentielle (1 Job à la fois).

## 2. Résultats — Exécution locale (`p4-churn-local`, 16/12/2026)

| Configuration | val_f1 médian | IQR | val_recall médian |
|---|---:|---:|---:|
| **logreg C=0.1** | **0.6279** | 0.0000 | 0.7647 |
| logreg C=1.0 (défaut J3) | 0.6275 | 0.0000 | 0.7701 |
| logreg C=10 | 0.6273 | 0.0000 | 0.7674 |
| rf d10_l5 (défaut J3) | 0.6170 | 0.0018 | 0.6872 |
| rf d10_l3 | 0.6110 | 0.0029 | 0.6658 |
| rf d15_l5 | 0.6103 | 0.0024 | 0.6658 |
| rf d15_l3 | 0.6051 | 0.0010 | 0.6390 |

### Observations (local)
- **logreg :** très faible sensibilité à `C` (écart `val_f1` = `0.0006` entre `C=0.1` et `C=10`). `C=0.1` gagne légèrement en `val_f1` (+0.0004) mais perd `0.0054` en `val_recall` par rapport à `C=1.0`. Arbitrage métier churn à documenter.
- **rf :** le défaut J3 (`max_depth=10`, `min_samples_leaf=5`) reste meilleur. Augmenter la profondeur (`depth=15`) dégrade la généralisation.

## 3. Résultats — Exécution cluster (`p4-churn`, à compléter)
- **Image :** `localhost/mlops-train:j4-dev` (ID `6aea3d47130a`, CSV `telco_churn.csv` 949K embarqué).
- **Smoke test (`job-smoke.yaml`) :** _en attente du registry local_.
- **Grille cluster (21 runs) :** _en attente du registry local_.

| Configuration | val_f1 médian | IQR | val_recall médian | Écart vs local |
|---|---:|---:|---:|---:|
| logreg C=0.1 | _à remplir_ | _à remplir_ | _à remplir_ | _à remplir_ |
| logreg C=1.0 (défaut J3) | _à remplir_ | _à remplir_ | _à remplir_ | _à remplir_ |
| logreg C=10 | _à remplir_ | _à remplir_ | _à remplir_ | _à remplir_ |
| rf d10_l5 (défaut J3) | _à remplir_ | _à remplir_ | _à remplir_ | _à remplir_ |
| rf d10_l3 | _à remplir_ | _à remplir_ | _à remplir_ | _à remplir_ |
| rf d15_l5 | _à remplir_ | _à remplir_ | _à remplir_ | _à remplir_ |
| rf d15_l3 | _à remplir_ | _à remplir_ | _à remplir_ | _à remplir_ |

## 4. Sélection finale & évaluation sur test
- **Critère retenu :** _à confirmer (`val_f1` vs `val_recall`)_.
- **Modèle retenu :** _à remplir après exécution cluster_.
- **Score test unique :** _à remplir_.
