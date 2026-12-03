[English](0006-read-only-order-lookup-and-identity-check.md) · **Français**

# ADR 0006 : Lecture de commande en lecture seule, avec vérification d'identité

- **Statut :** Acceptée
- **Date :** 2026-12-03
- **Précise :** la règle 5 de l'[ADR 0004](0004-guardrails-and-escalation-policy.fr.md)

## Contexte

"Où est ma commande ?" est l'une des questions les plus fréquentes du service client. Y répondre demande la commande, mais la commande contient des données personnelles. N'importe qui peut écrire à une boîte de support et citer un numéro de commande trouvé ou deviné.

Depuis le 1er janvier 2026, Shopify ne permet plus de créer de nouvelles applications personnalisées "anciennes" (legacy, celles créées dans l'administration de la boutique) : les nouvelles applications se créent dans le Dev Dashboard. Une application installée sur une boutique de la même organisation obtient un jeton d'API Admin par le "client credentials grant" (sans session du marchand, valable 24 heures).

## Options étudiées

1. **n8n lit la commande et l'envoie au cerveau.** n8n détient alors un identifiant Shopify, et chaque workflow doit refaire la vérification d'identité.
2. **Le cerveau lit lui-même la commande, en lecture seule, et vérifie l'identité à un seul endroit.**
3. **Demander au client de se connecter à son compte.** La vérification la plus forte, mais impossible par e-mail et trop lourde en chat.

## Décision

Option 2.

- **Une seule portée :** `read_orders`. Le client n'a aucune méthode qui écrit.
- **Données personnelles minimales :** parmi les données clients protégées, seul l'**e-mail** est demandé, parce que la vérification d'identité en a besoin. Ni nom, ni adresse, ni téléphone.
- **Vérification d'identité :** l'e-mail de l'expéditeur doit être celui de la commande (sans tenir compte des majuscules). Une commande sans e-mail ne correspond jamais. Les commandes envoyées par n8n sont vérifiées aussi.
- **Le modèle de rédaction ne voit jamais l'e-mail :** il est retiré une fois l'identité vérifiée.
- **Même réponse pour "introuvable" et "pas à vous" :** un inconnu ne peut pas distinguer un vrai numéro de commande d'un faux. La raison interne diffère (`order_not_found`, `order_identity_mismatch`) et un humain vérifie.
- **Pas de numéro dans le message :** un texte fixe le demande (`auto_send`, il ne révèle rien).
- **Échec fermé :** toute erreur Shopify (réseau, jeton refusé, données protégées non accordées) envoie le message à un humain (`order_lookup_failed`).
- **Correspondance exacte :** la recherche est approximative, donc seule la commande nommée exactement `#<numéro>` est utilisée.
- **Jeton en cache :** une demande de jeton par 24 heures, renouvelée 5 minutes avant l'expiration.
- **Nom de boutique strict :** `SHOPIFY_SHOP` doit être un simple sous-domaine, donc les requêtes ne peuvent aller que vers `*.myshopify.com`.

## Conséquences

- Avantage : un seul endroit à auditer ; n8n ne détient aucun identifiant Shopify.
- Avantage : aucune donnée de commande n'atteint un expéditeur à qui la commande n'appartient pas.
- Avantage : le modèle ne reçoit que ce dont une réponse a besoin.
- Coût : un client qui écrit depuis une autre adresse n'a pas de réponse automatique, volontairement.
- Coût : `read_orders` couvre les commandes des 60 derniers jours ; les plus anciennes demandent `read_all_orders`.
- Limite : la correspondance d'e-mail ne prouve pas que l'expéditeur contrôle la boîte si le canal e-mail lui-même est usurpé ; les contrôles SPF, DKIM et DMARC du courrier entrant relèvent du canal e-mail (bloc 3).

## Sources

- [Journal des changements Shopify, Legacy custom apps can't be created after January 1, 2026](https://changelog.shopify.com/posts/legacy-custom-apps-can-t-be-created-after-january-1-2026)
- [Shopify, Authenticate an app for stores in your organization](https://shopify.dev/docs/apps/build/dev-dashboard/get-api-access-tokens)
- [Shopify, Protected customer data](https://shopify.dev/apps/store/data-protection/protected-customer-data)
- [Shopify, requête orders (API GraphQL Admin 2026-10)](https://shopify.dev/docs/api/admin-graphql/2026-10/queries/orders)
