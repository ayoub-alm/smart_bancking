# Workflow – augmentation temporaire de plafond

Trois notions sont **séparées** dans le modèle et dans l'interface :

| Notion | Où | Exemples |
|---|---|---|
| **État métier** | `limit_requests.status` | `SUBMITTED`, `APPROVED`, `ACTIVE`… |
| **Décision humaine** | table `decisions` (toujours motivée, liée à une version) | `REQUEST_INFO`, `RECOMMEND_APPROVE`, `APPROVE`, `REJECT` |
| **Résultat d'exécution** | table `activation_attempts` | `PENDING`, `SUCCESS`, `FAILED`, `UNKNOWN` (réponse perdue) |

Une décision favorable (`APPROVED`) n'est **pas** un plafond actif : le plafond n'est `ACTIVE` qu'après confirmation de la banque simulée.

## Diagramme d'états

```mermaid
stateDiagram-v2
    [*] --> DRAFT : client / agent IA (brouillon persistant)
    DRAFT --> SUBMITTED : SUBMIT (confirmation explicite, règles OK)
    DRAFT --> CANCELLED : CANCEL (client)

    SUBMITTED --> INFO_REQUESTED : REQUEST_INFO (conseiller, motif)
    INFO_REQUESTED --> SUBMITTED : SUBMIT (client, même référence, version + 1)

    SUBMITTED --> APPROVED : APPROVE (conseiller, montant ≤ 30 000)
    SUBMITTED --> REJECTED : REJECT (conseiller, montant ≤ 30 000)
    SUBMITTED --> RECOMMENDED : RECOMMEND_APPROVE / RECOMMEND_REJECT (conseiller, montant > 30 000)
    RECOMMENDED --> APPROVED : APPROVE (superviseur de l'équipe ≠ recommandeur)
    RECOMMENDED --> REJECTED : REJECT (superviseur)

    SUBMITTED --> CANCELLED : CANCEL (client)
    INFO_REQUESTED --> CANCELLED : CANCEL (client)
    RECOMMENDED --> CANCELLED : CANCEL (client, pas encore de décision)

    APPROVED --> APPROVED : échec banque / réponse perdue → nouvelle tentative (même clé d'idempotence)
    APPROVED --> ACTIVE : ACTIVATION_SUCCEEDED (worker, confirmation banque)
    ACTIVE --> EXPIRED : EXPIRE (worker à l'échéance, plafond initial rétabli)

    REJECTED --> [*]
    CANCELLED --> [*]
    EXPIRED --> [*]
```

## Parcours couverts

- **Normal** : `DRAFT → SUBMITTED → APPROVED → ACTIVE → EXPIRED`.
- **Boucle de complément** : `SUBMITTED → INFO_REQUESTED → SUBMITTED`. La référence est conservée et la version passe de N à N+1. Chaque version soumise est figée dans `request_revisions`, et le motif est conservé dans `decisions`. Aucune activation n'est possible pendant l'attente.
- **Double validation** (> 30 000 DH) : `SUBMITTED → RECOMMENDED → APPROVED/REJECTED`. Le recommandeur ne peut pas valider, même s'il a les deux rôles (`SEPARATION_OF_DUTIES`).
- **Rejet** et **annulation** : ce sont des états terminaux. Aucune transition ne mène de `REJECTED` ou `CANCELLED` à `APPROVED`/`ACTIVE`, et le worker vérifie de nouveau l'état avant tout appel à la banque.
- **Échec d'activation** : la tentative est enregistrée `FAILED` (rien n'a été appliqué) ou `UNKNOWN` (délai dépassé, peut-être appliqué). La demande reste `APPROVED`. Le worker relance avec un backoff exponentiel en réutilisant la **même** clé d'idempotence. Au bout de 5 échecs, le job passe `DEAD` et le conseiller ou le superviseur peut relancer à la main (`RETRY_ACTIVATION`).
- **Expiration** : un job `EXPIRE` est planifié à `activated_at + durée`. La commande de démo `POST /requests/{id}/demo/expire-now` (ou `python -m app.cli expire-now PLF-…`) la rend reproductible.

La table de transitions est la source unique : [`backend/app/domain/transitions.py`](../backend/app/domain/transitions.py). Elle alimente à la fois les contrôles serveur et la liste `allowed_actions` renvoyée à l'interface.
