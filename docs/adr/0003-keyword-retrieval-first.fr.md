[English](0003-keyword-retrieval-first.md) · **Français**

# ADR 0003 : La recherche par mots-clés avant les vecteurs

- **Statut :** Acceptée
- **Date :** 2026-12-03

## Contexte

La base de connaissances est petite : 5 fichiers Markdown, 29 sections. Elle contient des politiques avec des chiffres exacts (délais, prix). Chaque réponse doit citer la section d'où elle vient. La recherche doit tourner hors ligne, sans service en plus.

## Options étudiées

1. **Une base de données vectorielle avec des embeddings.** Comprend les reformulations. Mais ajoute un service, un modèle d'embeddings et des coûts.
2. **Des embeddings gardés en mémoire.** Pas de service en plus. Mais il faut quand même un modèle d'embeddings et des appels d'API.
3. **Une recherche par mots-clés (BM25) en Python simple,** avec les fichiers découpés par titres.
4. **Envoyer toute la base au modèle à chaque fois.** Simple pour 29 sections. Mais cela coûte des tokens à chaque message et ne donne pas de signal clair "non couvert".

## Décision

Option 3. Les vecteurs viendront plus tard, seulement si l'évaluation réelle montre que la recherche est la première source d'erreurs.

- Les fichiers sont découpés à chaque titre `##`. Une référence de source ressemble à `returns.md#refund-window`.
- Score BM25 (k1 = 1,5, b = 0,75) ; le titre compte deux fois.
- Une petite table de synonymes convertit les mots français et quelques variantes anglaises vers les termes de la base.
- **Couvert** veut dire : meilleur score d'au moins 3,0, ou la meilleure section couvre au moins 90 % du poids de la question. Les deux seuils ont été calibrés sur le jeu d'évaluation.
- Non couvert : le cerveau escalade avec une réponse honnête "je ne sais pas encore".

## Conséquences

- Positif : pas de service en plus, déterministe, rapide, citations exactes.
- Coût : les reformulations et les synonymes hors table sont manqués. Le passage simulé montre un faux positif (les cartes cadeaux trouvent la section sur la sécurité des paiements) et un faux négatif ("livrer en Suisse").
- Coût : des seuils calibrés sur 60 cas peuvent coller à ces cas. Il faut les revérifier à chaque changement de la base.
