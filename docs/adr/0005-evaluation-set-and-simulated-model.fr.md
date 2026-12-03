[English](0005-evaluation-set-and-simulated-model.md) · **Français**

# ADR 0005 : Jeu d'évaluation étiqueté et modèle simulé dans la CI

- **Statut :** Acceptée
- **Date :** 2026-12-03

## Contexte

Les annonces des clients demandent une qualité mesurée : au moins 85 % de bonnes réponses, un tri en moins de 2 s en chat. Appeler une API payante à chaque envoi coûte trop cher. Et les résultats ne doivent jamais tromper le lecteur.

## Options étudiées

1. **Seulement des tests unitaires.** Gratuit. Mais aucune mesure globale de la qualité.
2. **Une évaluation réelle à chaque envoi.** De vrais chiffres. Mais cela coûte de l'argent et demande un secret dans la CI.
3. **Un jeu d'évaluation étiqueté,** lancé avec un modèle simulé par défaut et avec les vrais modèles à la demande ; des tests unitaires hors ligne dans la CI.

## Décision

Option 3.

- `evals/cases.jsonl` : 60 cas étiquetés, en anglais et en français. Ils couvrent chaque intention et chaque action. Chaque cas a une intention attendue, une action attendue, des phrases que le brouillon doit contenir et des phrases qu'il ne doit pas contenir.
- `uv run python -m evals.run` utilise `FakeLLM` ; `--live` utilise les vrais modèles et coûte des appels d'API.
- Mesures : précision du tri, précision de l'action, chiffres inventés, contrôles "doit contenir" et "ne doit pas contenir", latence médiane (p50) et 95e centile (p95).
- Les résultats de `FakeLLM` portent partout la mention **"simulated model"** (modèle simulé). Ils ne sont jamais présentés comme la performance d'un vrai modèle.
- La CI lance ruff et pytest avec `FakeLLM`. Les tests bloquent l'accès au réseau.

## Conséquences

- Positif : une CI gratuite et déterministe, qui protège les règles contre les régressions.
- Positif : le passage réel mesure les vrais modèles sur les mêmes cas.
- Coût : les scores simulés ne disent rien de la qualité des vrais modèles.
- Coût : 60 cas, c'est peu, et certains seuils ont été calibrés sur eux. Il faudra ajouter des cas mis de côté (vrais messages anonymisés).
