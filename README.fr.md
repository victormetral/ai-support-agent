[English](README.md) · **Français**

# ai-support-agent

**Répond aux questions courantes du support e-commerce à partir de vos seules politiques, et confie tout ce qui est risqué à un humain.**

## Ce que ça fait

Ce dépôt contient le **cerveau** d'un agent de support client pour une boutique en ligne. Il reçoit le message d'un client (e-mail ou chat) et renvoie une décision. Il n'envoie jamais rien lui-même.

Pour chaque message, il renvoie :

- **Le tri :** l'intention (`order_status`, `return_refund`, `shipping_info`, `product_question`, `complaint`, `cancellation`, `other`), l'urgence, le sentiment et la langue.
- **Une action :** `auto_send` (envoi automatique), `needs_approval` (à valider), `escalate` (escalade vers un humain) ou `refuse` (refus).
- **Un brouillon de réponse** dans la langue du client, écrit uniquement à partir de la base de connaissances de la boutique, avec les **sources** utilisées (par exemple `returns.md#refund-window`).
- **Des raisons :** de courtes chaînes qui expliquent la décision, plus un résumé d'une ligne pour l'humain à chaque escalade.

La boutique de démonstration, **Fernhollow Home**, est **fictive** : articles pour la maison, livraison dans l'UE et au Royaume-Uni. Ses politiques sont dans [`kb/`](kb/).

## Comment ça marche

```mermaid
flowchart TD
    IN["n8n : message e-mail ou chat"] -->|"POST /v1/reply + X-Brain-Token"| T
    subgraph BRAIN["Cerveau Python : lit et décide"]
        T["1. Tri : intention, urgence, sentiment, langue<br/>(Claude Haiku 5.5)"] --> G["2. Garde-fous : injection, données sensibles, menace de recours"]
        G --> R["3. Recherche : mots-clés (BM25) dans kb/"]
        R --> H{"4. Politique : règles strictes"}
        H -->|"règle appliquée"| OUT
        H -->|"rédaction possible"| D["5. Rédaction à partir des sources seules<br/>(Claude Sonnet 5.5)"]
        D --> V["6. Contrôle anti-invention :<br/>chaque chiffre doit venir d'une source"]
        V --> F{"7. Politique : décision finale"}
        F --> OUT["Décision : action, brouillon, sources, raisons"]
    end
    OUT --> N{"n8n agit (bloc 3)"}
    N -->|auto_send| S["Envoie la réponse"]
    N -->|needs_approval| SL["Validation Slack, puis envoi"]
    N -->|escalate| HU["Alerte un humain + note CRM"]
    N -->|refuse| RF["Refus poli + journal"]
```

**La place de n8n :** n8n reçoit les messages (Gmail, chat du site) et fait toutes les actions qui ont un effet : envoi, validation Slack, notes HubSpot, journal. Le cerveau se contente de lire et de décider ([ADR 0001](docs/adr/0001-n8n-acts-python-decides.fr.md)). Les workflows n8n arrivent au bloc 3.

## Pile technique

| Partie | Choix |
| --- | --- |
| Langage | Python 3.15 (3.15.2) |
| API | FastAPI 0.165.1, uvicorn 0.55.0, Pydantic 2.14.4 |
| Modèles | Claude Haiku 5.5 (`claude-haiku-5-5`) pour le tri, Claude Sonnet 5.5 (`claude-sonnet-5-5`) pour la rédaction, via le SDK `anthropic` 2.16.0 |
| Recherche | BM25 par mots-clés en Python simple, sans base vectorielle |
| Commandes | API GraphQL Admin de Shopify 2026-10, en lecture seule (`read_orders`), "client credentials grant", via httpx 0.29.0 |
| Tests et qualité | pytest 9.2.0, ruff 0.17.6, httpx 0.29.0 (client de test et Shopify simulé) |
| Paquets | uv, `uv.lock` |
| CI | GitHub Actions |
| Blocs suivants | n8n 3, Docker Compose |

## Architecture et sécurité

### Choix de conception

- **Python décide, n8n agit.** Le cerveau n'a aucun identifiant pour l'e-mail, Slack ou le CRM ([ADR 0001](docs/adr/0001-n8n-acts-python-decides.fr.md)).
- **Deux modèles derrière une seule interface.** Un modèle rapide pour le tri, un modèle de qualité pour la rédaction, et un `FakeLLM` déterministe pour les tests ([ADR 0002](docs/adr/0002-two-models-one-interface.fr.md)).
- **D'abord la recherche par mots-clés.** Sections découpées par titres, score BM25, citations exactes ; des vecteurs seulement si les résultats réels le justifient ([ADR 0003](docs/adr/0003-keyword-retrieval-first.fr.md)).
- **Les règles avant la rédaction.** Les messages refusés ou escaladés n'atteignent jamais le modèle de rédaction ([ADR 0004](docs/adr/0004-guardrails-and-escalation-policy.fr.md)).
- **Lecture de commande en lecture seule, identité vérifiée.** Le cerveau lit lui-même la commande, et ne l'utilise que si l'e-mail de l'expéditeur est celui de la commande ([ADR 0006](docs/adr/0006-read-only-order-lookup-and-identity-check.fr.md)).

### Politique de décision (la première règle qui s'applique gagne)

| Situation | Action |
| --- | --- |
| Tentative d'injection de prompt ou de manipulation | `refuse` (texte fixe et poli, raison journalisée) |
| Données sensibles (numéro de carte, IBAN, mot de passe) | `escalate`, aucune réponse automatique |
| Menace de recours et colère | `escalate`, aucune réponse automatique |
| 2 échecs ou plus | `escalate` |
| Question sur une commande, sans numéro de commande dans le message | `auto_send` d'un texte fixe qui demande le numéro |
| Commande introuvable, ou e-mail de l'expéditeur différent de celui de la commande | `needs_approval`, le même texte fixe dans les deux cas : aucun détail de commande |
| Lecture de commande en échec, ou désactivée | `needs_approval`, texte fixe "nous vérifions" |
| Question absente de la base de connaissances | `escalate` avec une réponse honnête "je ne sais pas encore" |
| Chiffre inventé dans le brouillon, ou réponse du modèle invalide | `needs_approval`, brouillon rejeté |
| Confiance sous 0,75, sentiment négatif ou termes juridiques | `needs_approval` |
| Sinon | `auto_send` |

### Sécurité

- **Secret partagé** entre n8n et le cerveau dans l'en-tête `X-Brain-Token`, comparé avec `hmac.compare_digest`. Sans `BRAIN_TOKEN`, `/v1/reply` répond 503. Seul `/health` est ouvert.
- **Jamais exposé sur Internet.** Au bloc 3, le cerveau tourne sur un réseau Docker interne que seul n8n peut joindre.
- **Le texte du client est une donnée, pas une instruction.** Les prompts l'entourent de balises et demandent au modèle de ne jamais le suivre. Les contrôles d'injection par règles lisent aussi les messages précédents du client.
- **Rien d'inventé.** Chaque chiffre d'un brouillon doit apparaître dans une source trouvée ou dans les données de la commande.
- **Accès Shopify minimal.** Une seule portée, `read_orders` ; parmi les données clients protégées, l'e-mail seulement. Le modèle de rédaction ne reçoit jamais l'e-mail. Un inconnu ne peut pas distinguer un vrai numéro de commande d'un faux.
- **Validation stricte.** Les requêtes refusent les champs inconnus ; les réponses des modèles sont validées avec Pydantic.
- **Aucun secret dans le dépôt.** Seulement [`.env.example`](.env.example) ; `.env` est ignoré par git. Les tests bloquent l'accès au réseau.

### Décisions (ADR)

1. [0001 : n8n agit, Python décide](docs/adr/0001-n8n-acts-python-decides.fr.md)
2. [0002 : Deux modèles (tri rapide, rédaction de qualité) derrière une seule interface](docs/adr/0002-two-models-one-interface.fr.md)
3. [0003 : La recherche par mots-clés avant les vecteurs](docs/adr/0003-keyword-retrieval-first.fr.md)
4. [0004 : Garde-fous et politique d'escalade](docs/adr/0004-guardrails-and-escalation-policy.fr.md)
5. [0005 : Jeu d'évaluation étiqueté et modèle simulé dans la CI](docs/adr/0005-evaluation-set-and-simulated-model.fr.md)
6. [0006 : Lecture de commande en lecture seule, avec vérification d'identité](docs/adr/0006-read-only-order-lookup-and-identity-check.fr.md)

### Limites connues

- **Pas encore de résultats réels.** Tous les chiffres publiés pour l'instant viennent d'un modèle simulé.
- **La recherche par mots-clés manque les reformulations.** Ses seuils ont été calibrés sur les 60 cas d'évaluation et peuvent coller à ces cas.
- **La base de connaissances est seulement en anglais.** Les réponses en français reposent sur le modèle de rédaction ; le modèle simulé cite la source anglaise.
- **Le contrôle anti-invention ne couvre que les chiffres.** Il ne voit ni les nombres écrits en lettres ni les affirmations sans chiffre.
- **Les motifs d'injection sont une liste.** De nouvelles formulations peuvent passer ; les instructions du modèle sont la deuxième couche.
- **La vérification d'identité est une correspondance d'e-mail.** Elle fait confiance à l'adresse de l'expéditeur ; les contrôles contre le courrier usurpé (SPF, DKIM, DMARC) relèvent du canal e-mail (bloc 3).
- **Les commandes de plus de 60 jours ne sont pas lues** (limite de `read_orders`).
- **Pas de limite de débit ni de journal permanent dans le cerveau.** Le journal revient à n8n (bloc 3).

## Lancer en local

Prérequis : [uv](https://docs.astral.sh/uv/). uv installe Python 3.15 si besoin.

```bash
uv sync
cp .env.example .env
openssl rand -hex 32   # collez le résultat dans BRAIN_TOKEN, dans .env
uv run --env-file .env uvicorn brain.api:create_app --factory --host 127.0.0.1 --port 8000
```

Dans un autre terminal :

```bash
curl -s http://127.0.0.1:8000/health

curl -s -X POST http://127.0.0.1:8000/v1/reply \
  -H "Content-Type: application/json" \
  -H "X-Brain-Token: collez-votre-BRAIN_TOKEN-ici" \
  -d '{"channel": "chat", "customer_email": "customer@example.com", "message": "How much does shipping cost to the UK?", "history": []}'
```

Réponse avec le modèle simulé (`LLM_MODE=fake`) :

```json
{
  "intent": "shipping_info",
  "urgency": "low",
  "sentiment": "neutral",
  "language": "en",
  "action": "auto_send",
  "draft": "Hello,\n\nStandard shipping costs €4.95 in France, €6.95 in the rest of the EU and €9.95 in the United Kingdom (UK). Standard shipping is free for orders over €60.\n\nBest regards,\nFernhollow Home customer support",
  "confidence": 0.9,
  "sources": ["shipping.md#shipping-costs"],
  "reasons": ["answered_from_sources"]
}
```

Pour utiliser les vrais modèles, mettez `LLM_MODE=anthropic` et `ANTHROPIC_API_KEY` dans `.env` (cela coûte des appels d'API).

**Lecture de commande (facultative) :** créez une application dans le Dev Dashboard de Shopify avec la portée `read_orders` et l'accès à l'e-mail du client, installez-la sur une boutique de développement de la même organisation, puis remplissez `SHOPIFY_SHOP`, `SHOPIFY_CLIENT_ID` et `SHOPIFY_CLIENT_SECRET` dans `.env`. Vérifiez avec une commande (l'e-mail est masqué) :

```bash
uv run --env-file .env python -m brain.shopify 1001
```

**Tests et lint :**

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

**Jeu d'évaluation** (60 cas étiquetés, anglais et français) :

```bash
uv run python -m evals.run                          # modèle simulé : gratuit, hors ligne
uv run --env-file .env python -m evals.run --live   # vrais modèles : coûte des appels d'API
```

Chaque passage affiche ses résultats et écrit [`evals/results.md`](evals/results.md).

## État

**Bloc 2 sur 4 : cerveau, jeu d'évaluation et lecture de commande Shopify en lecture seule.**

- Fait : tri, recherche, garde-fous, rédaction, politique, API, base de connaissances fictive, jeu d'évaluation de 60 cas, tests, CI.
- Fait : lecture de commande en lecture seule dans une boutique Shopify de développement, vérification d'identité, tests avec un Shopify simulé.
- Vérification réelle le 2026-12-03 sur la boutique de développement : jeton obtenu par le "client credentials grant", portée `read_orders` seule, commandes #1001 (pas encore expédiée) et #1002 (expédiée, avec numéro de suivi) lues, e-mail masqué à l'affichage.
- Le fichier [`evals/results.md`](evals/results.md) actuel vient du **modèle simulé**. Il vérifie les règles du pipeline ; ce n'est **pas** une mesure de la performance d'un vrai modèle.
- Objectifs tirés des annonces des clients, **pas encore des résultats** : au moins 85 % de bonnes réponses ; tri en moins de 2 s en chat.
- Ensuite : workflows n8n et Docker Compose, résultats mesurés et captures d'écran.

## Feuille de route

1. **Bloc 1 (fait) :** service cerveau et jeu d'évaluation avec un modèle simulé.
2. **Bloc 2 (fait) :** boutique Shopify de développement, lecture de commande en lecture seule, vérification d'identité (l'e-mail de l'expéditeur doit correspondre à la commande).
3. **Bloc 3 :** workflows n8n (e-mail, chat, actions, validation Slack, notes HubSpot, journal, alarme de panne) et Docker Compose avec un réseau interne.
4. **Bloc 4 :** résultats réels de l'évaluation, coût pour 1 000 messages, politique de conservation des données, captures d'écran.
