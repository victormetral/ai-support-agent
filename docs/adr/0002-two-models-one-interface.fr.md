[English](0002-two-models-one-interface.md) · **Français**

# ADR 0002 : Deux modèles (tri rapide, rédaction de qualité) derrière une seule interface

- **Statut :** Acceptée
- **Date :** 2026-12-03

## Contexte

Le tri s'applique à chaque message. Il doit être rapide (objectif : moins de 2 s en chat) et peu coûteux. La rédaction demande de la qualité et doit coller aux sources. Elle s'applique à moins de messages : les messages refusés ou escaladés ne l'atteignent jamais. Les tests et la CI ne doivent jamais appeler une API payante.

## Options étudiées

1. **Un seul modèle de qualité pour tout.** Simple. Mais lent et cher pour une tâche de classement.
2. **Un seul modèle rapide pour tout.** Peu cher. Mais des réponses plus faibles.
3. **Un modèle rapide pour le tri et un modèle de qualité pour la rédaction, derrière une petite interface,** avec une imitation hors ligne pour les tests.

## Décision

Option 3.

- Tri : **Claude Haiku 5.5** (`claude-haiku-5-5`), effort `low`. Anthropic le présente comme son modèle actuel le plus rapide, fait pour le classement et l'aiguillage.
- Rédaction : **Claude Sonnet 5.5** (`claude-sonnet-5-5`), effort `medium`.
- Les identifiants des modèles viennent de l'environnement (`TRIAGE_MODEL`, `DRAFT_MODEL`). Changer de modèle ne demande aucun changement de code.
- `brain/llm.py` définit un protocole `LLM` (`typing.Protocol`) avec deux méthodes : `classify` et `draft`.
- `AnthropicLLM` utilise le SDK officiel `anthropic` (API Messages). Il demande un JSON strict et le valide avec Pydantic. Une réponse invalide donne une confiance de 0 : un humain reprend la main.
- `FakeLLM` suit des règles de mots-clés déterministes. C'est le choix par défaut (`LLM_MODE=fake`). Il sert aux tests, à la CI et à l'évaluation par défaut.

## Conséquences

- Positif : le coût et la latence suivent le travail. Prix par million de tokens en entrée : à partir de 0,10 $ pour Haiku 5.5, 2 $ pour Sonnet 5.5 ([Anthropic, vue d'ensemble des modèles](https://platform.claude.com/docs/en/models/overview), consulté le 2026-12-03).
- Positif : tout le pipeline tourne hors ligne et gratuitement.
- Coût : deux prompts à maintenir.
- Coût : `FakeLLM` n'est pas un modèle. Ses scores ne disent rien de la qualité des vrais modèles (voir l'[ADR 0005](0005-evaluation-set-and-simulated-model.fr.md)).
