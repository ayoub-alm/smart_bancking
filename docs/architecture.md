# Architecture et choix techniques

```mermaid
flowchart LR
    B[Navigateur<br/>Angular 22] -- OIDC PKCE --> K[Keycloak<br/>realm bank]
    B -- "/ et /api (même origine)" --> G[nginx gateway]
    G --> F[frontend<br/>nginx statique]
    G -- round-robin DNS --> A1[API FastAPI #1]
    G --> A2[API FastAPI #N]
    A1 & A2 -- JWKS en cache --> K
    A1 & A2 --> P[(PostgreSQL)]
    A1 & A2 -- function calling --> L[Gemini<br/>ou Mock]
    W1[Worker #1..N] -- SKIP LOCKED --> P
    W1 -- Idempotency-Key --> S[Banque simulée]
    S --> P
    PR[Prometheus] -. DNS SD .-> A1 & A2 & W1 & S & K
    GR[Grafana] --> PR
```

| Composant | Rôle | Pourquoi |
|---|---|---|
| Angular 22 | Interface client, conseiller et superviseur | Dernière version, zoneless et signals ; reprend le style du front MA_CRM |
| FastAPI | API REST, règles, workflow, outils de l'agent | Async, Pydantic pour valider les entrées |
| PostgreSQL | Données, invariants, outbox, idempotence, audit | Une seule brique fiable pour tout : **ni Redis ni Kafka** |
| Keycloak | Identité et rôles (RBAC) | Rôles portés par un jeton signé et vérifié localement |
| Worker | Activation, relances, expiration | Les appels réseau à la banque ne bloquent pas les requêtes HTTP |
| Banque simulée | Service séparé et idempotent, avec injection de pannes | Simuler de façon réaliste les échecs et les réponses perdues sur HTTP |
| Prometheus et Grafana | Télémétrie métier, IA et HTTP | Demandé ; tableau de bord et alertes provisionnés |

## Données

- `limit_requests` : l'état métier, avec deux compteurs distincts.
  - `revision` est la version métier (+1 à chaque soumission).
  - `lock_version` est la version technique (+1 à chaque mutation), utilisée pour la concurrence optimiste.
- `request_revisions` est un instantané immuable de chaque version soumise.
- `decisions` contient les décisions humaines : acteur, rôle, version, motif.
- `activation_attempts` contient les résultats d'exécution, `outbox_jobs` le travail du worker.
- `confirmations` et `idempotency_keys` protègent la soumission.
- `audit_events` est le journal complet, refus compris.
- Montants en DH entiers. Les identités sont la projection locale des utilisateurs Keycloak : `users.id` vaut le `sub`, et les rôles viennent toujours du jeton.

## Concurrence et cohérence

| Risque | Mécanisme |
|---|---|
| Deux soumissions simultanées sur un compte | Index unique partiel `uq_request_open_per_account`, combiné à `SELECT … FOR UPDATE` sur la demande |
| Deux acteurs sur la même version | `If-Match: <lock_version>` obligatoire ; une version périmée renvoie **409 STALE_VERSION** et l'UI recharge |
| Double clic ou relance réseau | `Idempotency-Key` ; la réponse est stockée dans la même transaction et rejouée à l'identique |
| Confirmation ancienne réutilisée | Confirmation à usage unique, liée à l'action, au hash des paramètres affichés et à `lock_version` |
| Approbation sans activation, ou l'inverse | Outbox transactionnelle : le job `ACTIVATE` est écrit dans la transaction de la décision |
| Double activation | Clé d'idempotence stable `activate:<id>` côté banque, plus un index `uq_job_pending` |
| Plusieurs workers | `FOR UPDATE SKIP LOCKED`, avec un bail de 30 s (job repris si le worker tombe) |

Ces invariants sont portés par la base, donc ils restent vrais avec N réplicas de l'API et des workers. Le passage à l'échelle a été vérifié avec `--scale api=3 --scale worker=3`.

## Reprise après incident (banque simulée)

| Situation | Résultat de la tentative | Effet sur la demande |
|---|---|---|
| Erreur 5xx ou banque injoignable | `FAILED` | Rien n'a été appliqué ; relance avec backoff |
| Délai dépassé (réponse perdue) | `UNKNOWN` | La relance avec la même clé renvoie l'opération d'origine (`replayed: true`), sans nouvelle application |
| Succès | `SUCCESS` | `ACTIVE`, `activated_at` vaut l'horodatage de la banque, l'expiration est planifiée |
| 5 échecs | Job `DEAD` | Alerte Prometheus et bouton « Relancer l'activation » |

## Intégration IA

| Sujet | Détail |
|---|---|
| Fournisseur | Google Gemini (`gemini-3.8-flash`, configurable) via le SDK `google-genai`, en function calling. L'exécution automatique des outils est **désactivée** : c'est le serveur qui les exécute. |
| Modes | `mock` : déterministe, utilisé pour les tests et la démo. `gemini` : réel, clé dans `GEMINI_API_KEY` côté serveur uniquement. `disabled` : simule une panne. |
| Données transmises | Le message, les 8 derniers échanges texte (envoyés par le navigateur, aucun stockage serveur) et les résultats d'outils. Aucune clé, jeton ni identifiant d'un autre client. |
| Délais | 20 s par appel LLM, 5 tours d'outils au maximum, 4096 jetons de sortie au maximum (réflexion comprise, niveau « low »). |
| Erreurs | Si le LLM est indisponible : **503 AI_UNAVAILABLE**, l'UI masque le chat et le formulaire reste utilisable. Si l'erreur survient après un outil, le résultat de l'outil est conservé et un bloc d'erreur est ajouté. |
| Coût | Quota quotidien par client (`AGENT_DAILY_CALL_LIMIT`, 50 appels par défaut), jetons mesurés (`agent_llm_tokens_total`). |
| Outils | `get_my_limit_status`, `get_rules`, `get_request_status`, `prepare_draft`, `propose_submission`. **Aucun** outil ne permet d'approuver, d'activer, de modifier des droits ou le statut du dossier. |
| Sécurité | Les outils s'exécutent avec l'identité du jeton. Un identifiant fourni par le modèle n'est qu'un indice, revérifié par `access.py`. Les messages sont traités comme des données. Le prompt rappelle ces règles, mais **ce n'est pas lui qui les fait respecter** : c'est le serveur. |
| Restitution | Blocs typés : donnée système, explication IA, action effectuée (produite uniquement par un outil réussi), confirmation requise, erreur. |
| Journalisation | Chaque appel d'outil est audité avec ses arguments numériques ; le texte libre est masqué. Les conversations ne sont pas journalisées. |

RAG et multi-agent ne sont pas utilisés : les règles tiennent dans un contexte maîtrisé (outil `get_rules` et prompt système), et un seul agent outillé suffit au parcours.
