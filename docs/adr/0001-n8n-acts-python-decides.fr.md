[English](0001-n8n-acts-python-decides.md) · **Français**

# ADR 0001 : n8n agit, Python décide

- **Statut :** Acceptée
- **Date :** 2026-12-03

## Contexte

L'agent de support reçoit des e-mails et des messages de chat. Il doit répondre, écrire des notes dans le CRM, alerter un humain et tenir un journal. Les annonces des clients demandent des workflows n8n. Elles demandent aussi des réponses fiables et mesurées. Envoyer un message au client est l'étape risquée : on ne peut pas l'annuler.

## Options étudiées

1. **Tout dans n8n** (nœud AI Agent, nœuds Code). Rapide à construire. Mais la logique est éparpillée et difficile à tester.
2. **Tout en Python** (e-mail, chat, Slack, HubSpot). Facile à tester. Mais on refait des intégrations que n8n possède déjà, et le client perd le workflow visuel qu'il demande.
3. **Partage :** n8n gère les canaux et toutes les actions qui ont un effet. Un service Python lit le message et décide.

## Décision

Option 3 : **"Python lit et décide ; n8n agit."**

- Le cerveau expose `POST /v1/reply`. Il renvoie une décision : `action`, `draft`, `sources`, `reasons`.
- Il n'a aucun identifiant pour envoyer un e-mail, écrire dans Slack ou dans HubSpot. Il ne peut rien envoyer.
- n8n l'appelle avec un secret partagé dans l'en-tête `X-Brain-Token`. La comparaison se fait en temps constant.
- Le cerveau n'est jamais exposé sur Internet. Le bloc 3 le place sur un réseau Docker interne.

## Conséquences

- Positif : la logique de décision est testée et évaluée hors ligne.
- Positif : la validation humaine est à un seul endroit (n8n, Slack).
- Positif : même une injection de prompt réussie ne peut rien faire envoyer au cerveau.
- Coût : deux environnements à déployer et à surveiller.
- Coût : le contrat entre n8n et le cerveau doit rester stable, d'où le préfixe `/v1/`.
- Coût : un appel réseau de plus par message.
