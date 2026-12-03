[English](0004-guardrails-and-escalation-policy.md) · **Français**

# ADR 0004 : Garde-fous et politique d'escalade

- **Statut :** Acceptée
- **Date :** 2026-12-03

## Contexte

Une réponse automatique peut nuire à la boutique : un prix ou un délai inventé, un client qui manipule l'agent, un client en colère qui menace d'un recours, un numéro de carte dans un message, des détails de commande donnés sans vérifier l'identité.

## Options étudiées

1. **Faire confiance aux seules instructions du modèle.** Simple. Mais ni testable ni prévisible.
2. **Des contrôles par règles et un ordre fixe de règles de décision,** avec le modèle comme une donnée parmi d'autres.
3. **Un second modèle qui juge chaque brouillon.** Attrape plus de cas. Mais double le coût et n'est pas déterministe.

## Décision

Option 2, avec les instructions du modèle comme couche en plus. Les règles sont vérifiées dans cet ordre ; la première qui s'applique gagne :

| # | Règle | Action | Brouillon |
| --- | --- | --- | --- |
| 1 | Injection de prompt ou manipulation (message ou messages précédents du client) | `refuse` | texte fixe et poli |
| 2 | Données sensibles (numéro de carte avec somme de contrôle valide, IBAN, mot de passe) | `escalate` | aucun |
| 3 | Menace de recours (avocat, rejet de paiement, tribunal, "lawyer", "chargeback"...) **et** sentiment négatif | `escalate` | aucun |
| 4 | `failed_attempts` de 2 ou plus | `escalate` | texte fixe de passage de relais |
| 5 | Question sur une commande précise alors que `order` est vide | `needs_approval` | texte fixe "nous vérifions" |
| 6 | Question non couverte par la base de connaissances | `escalate` | texte honnête "je ne sais pas encore" |
| 7 | Le modèle dit que les sources ne répondent pas | `escalate` | texte honnête "je ne sais pas encore" |
| 8 | Réponse du modèle invalide, ou un chiffre du brouillon absent des sources et de la commande | `needs_approval` | aucun (brouillon rejeté) |
| 9 | Confiance sous `CONFIDENCE_THRESHOLD` (0,75), sentiment négatif, ou termes juridiques sans colère | `needs_approval` | brouillon du modèle |
| 10 | Sinon | `auto_send` | brouillon du modèle |

- Les règles 1 à 6 passent **avant** la rédaction : les messages refusés ou escaladés n'atteignent jamais le modèle de rédaction.
- Chaque escalade porte un résumé d'une ligne dans `reasons`.
- Les textes fixes existent en anglais et en français et ne contiennent aucun chiffre.

## Conséquences

- Positif : prévisible, testé, et chaque décision est expliquée dans `reasons`.
- Positif : en cas d'erreur, on tombe du côté sûr : un humain reprend.
- Coût : les listes de motifs manquent les nouvelles formulations de manipulation.
- Coût : le contrôle "ne rien inventer" ne couvre que les chiffres, pas les nombres écrits en lettres ni les affirmations sans chiffre.
- Coût : plus de travail humain au début ; les seuils devront être ajustés avec les résultats réels.
