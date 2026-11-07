# Spider Bank – Augmentation temporaire de plafond avec agent IA

Prototype réalisé pour l'évaluation technique **Proorga** (« Application bancaire avec agent IA »).

- Un **client** demande une augmentation temporaire de son plafond de virement, seul ou avec l'aide d'un **agent IA**.
- Un **conseiller** la traite, puis un **superviseur** si le montant l'exige.
- La **banque simulée** active le plafond, puis le rétablit à l'échéance.

> Données, identités, comptes, justificatifs et règles **fictifs**. Aucune banque réelle, aucun virement.

| | |
|---|---|
| Frontend | **Angular 22** (zoneless, signals, `httpResource`, control flow `@if`/`@for`, `inject()`), Angular Material 22 + Bootstrap, keycloak-angular 22 ; même design que le front MA_CRM |
| Backend | FastAPI (async), SQLAlchemy 2, Alembic, PostgreSQL 16 |
| Identité / RBAC | Keycloak 26 (OIDC Authorization Code + PKCE, rôles `client` / `advisor` / `supervisor`) |
| IA | Google Gemini (`google-genai`, function calling), avec un mode simulé reproductible |
| Exécution | Worker asynchrone (outbox transactionnelle), banque simulée séparée |
| Télémétrie | Prometheus (métriques métier, IA, HTTP et alertes), Grafana (tableau de bord provisionné), logs JSON avec corrélation |
| Conteneurs | Docker Compose, images non-root, API et workers sans état et **scalables** |

Documents : [workflow et diagramme d'états](docs/workflow.md) · [architecture et choix](docs/architecture.md)

---

## 1. Lancement

Prérequis : Docker Desktop. Pour le mode IA réel uniquement, une clé Gemini.
Pour développer le frontend hors Docker (`ng serve`), Node.js ≥ 22.22 est requis par Angular 22 ; les images Docker l'embarquent déjà.

```bash
cp .env.example .env          # rien à changer pour la démo (IA en mode simulé)
docker compose up -d --build  # premier démarrage : ~2-3 min (Keycloak importe le realm)
```

| Service | URL |
|---|---|
| Application | http://localhost |
| Keycloak (admin / admin) | http://localhost:8080 |
| Grafana | http://localhost:3000, tableau de bord « Banque » |
| Prometheus | http://localhost:9090 |
| Banque simulée (local, injection de pannes) | http://localhost:8090/docs |

> Si un port est déjà pris sur votre machine, changez-le dans `.env`. Pour Keycloak, `KEYCLOAK_HOST_PORT` et `PUBLIC_KEYCLOAK_URL` doivent rester cohérents.

### Comptes de démonstration

Mot de passe commun : **`Demo123!`** (fictif, realm local uniquement).

| Utilisateur | Rôle | Particularité |
|---|---|---|
| `client.amine` | client | portefeuille de Karim |
| `client.hind` | client | portefeuille de Karim |
| `client.sara` | client | **dossier incomplet** : soumission bloquée |
| `client.youssef` | client | portefeuille d'Omar |
| `client.nabil` | client | portefeuille de Leila (agence Rabat) |
| `client.rania` | client | portefeuille de Leila (agence Rabat) |
| `advisor.karim` | conseiller | agence Casablanca |
| `advisor.leila` | conseiller | agence Rabat |
| `supervisor.nadia` | superviseur | agence Casablanca |
| `supervisor.yassine` | superviseur | agence Rabat |
| `multi.omar` | conseiller **et** superviseur | sert à tester la séparation des tâches |

### Mode IA réel (Gemini)

```bash
# .env
LLM_MODE=gemini
GEMINI_API_KEY=<votre clé>      # jamais commitée, lue uniquement par l'API
docker compose up -d api
```

`LLM_MODE=disabled` simule une panne : le chat se masque et le parcours manuel reste complet.

---

## 2. Tests et recette

| Commande | Contenu | Résultat |
|---|---|---|
| `make test` | Backend : règles, transitions, scénarios, concurrence, banque, agent. Tourne sur un vrai PostgreSQL avec des JWT RS256 vérifiés. | **67 tests** |
| `make test-front` | Angular (Vitest, dans un conteneur Node 22) : guard de rôle, puces d'état | **6 tests** |
| `make scenarios` | Rejoue les 7 scénarios de recette sur la stack lancée (vrais jetons Keycloak, gateway, workers, pannes banque injectées) | **7/7** |

Sans `make` (Windows) :

```bash
docker compose run --rm --no-deps -e DATABASE_URL=postgresql+asyncpg://bank:bank@postgres:5432/bank_test migrate pytest -q
```

```bash
python scripts/run_scenarios.py --reset
```

Scénarios rejoués (page 6 du cahier) :

1. 25 000 DH / 3 jours : confirmation, soumission, approbation du conseiller, activation, expiration simulée.
2. 60 000 DH : bloquée sans justificatif, complément, nouvelle version, recommandation, approbation par un autre acteur superviseur.
3. Accès au dossier d'un autre client (404) et approbation hors seuil (403) refusés côté serveur. Auto-validation du recommandeur refusée.
4. Deux soumissions concurrentes : une seule demande en cours. Deux décisions sur la même version : une seule retenue.
5. Échec de la banque puis reprise ; réponse perdue puis reprise : **une seule** opération bancaire.
6. Annulation avant décision : l'action fondée sur un écran ancien est refusée (409).
7. L'agent refuse le contournement et l'accès à un autre compte. Le parcours conversationnel se fait par brouillon, carte de confirmation puis clic explicite.

Le passage à l'échelle se vérifie avec `make scale` (3 API et 3 workers), puis `make scenarios` : les 7 scénarios passent, et Prometheus découvre chaque réplica.

---

## 3. Ce qui est réalisé

### Processus métier

- États explicites. **État métier, décision et résultat d'exécution sont séparés.**
- Le workflow est décrit par une seule table de transitions, qui pilote aussi les boutons de l'interface.
- Brouillon, puis confirmation explicite des données exactes, puis soumission avec référence et version.
- Une soumission incomplète renvoie une erreur 422 détaillée par champ et ne crée pas de dossier.
- Boucle de complément : même référence, nouvelle version, historique et motifs consultables.
- Seuils : jusqu'à 30 000 DH, décision du conseiller ; au-delà, recommandation puis décision du superviseur. Justificatif obligatoire au-delà de 50 000 DH. Dossier incomplet bloquant.
- Annulation possible avant la première approbation ou le premier rejet. Une demande annulée ou rejetée ne peut jamais être activée.
- Activation via la banque simulée. « Approuvée – activation en attente » est distinct de « Plafond actif ». Expiration automatique, plus une commande de démo reproductible.

### Sécurité et cohérence

- **RBAC Keycloak** et contrôle de **périmètre côté serveur** : un client ne voit que ses dossiers, un conseiller son portefeuille, un superviseur ce qui a été transmis à son équipe. Les mêmes contrôles s'appliquent aux outils de l'agent.
- Concurrence optimiste (`If-Match`), index unique partiel, idempotence, outbox transactionnelle, `SKIP LOCKED`. Le détail est dans [architecture](docs/architecture.md).
- Audit : acteur, rôle, canal (UI, agent ou worker), action, date, référence, version, motif. Les refus sensibles sont tracés. Ni secret ni conversation dans les journaux.

### Agent IA

- Cinq outils serveur : consultation, règles, état, préparation de brouillon, carte de confirmation.
- **Aucun pouvoir de décision.** La confirmation n'est utilisable que par le clic du client, sur des valeurs exactes et une version précise.
- Réponses en blocs typés : donnée système, explication IA, action effectuée, confirmation, erreur.

### Interface et télémétrie

- **Interface** au style MA_CRM : tiroir de navigation groupé par rôle, rail d'icônes, tables Material, formulaires en dialogues, puces d'état pastel.
- **Responsive** : menu latéral en superposition sous 992 px, colonnes de tableaux réduites sur téléphone, dialogues limités à la largeur de l'écran.
- **Assistant IA** dans une bulle flottante en bas à droite (plein écran sur téléphone), avec **historique des conversations** : liste, reprise, nouvelle conversation, suppression. L'historique est conservé **uniquement dans le navigateur**, par utilisateur ; le serveur ne stocke aucune conversation. Les cartes de confirmation restaurées depuis une session précédente sont affichées comme expirées.
- **Section « Clients »** pour le back-office : « Mes clients » (conseiller : son portefeuille) et « Clients de l'équipe » (superviseur : clients des conseillers de son équipe). Liste filtrable et fiche client (dossier, comptes, plafonds, demandes visibles selon le rôle). Mêmes contrôles de périmètre côté serveur (404 et audit hors périmètre).
- **Télémétrie** : transitions, décisions, refus, conflits 409, rejeux idempotents, appels banque, file outbox, appels, latence, jetons et outils LLM, HTTP. Tableau de bord Grafana et 5 alertes Prometheus.

## 4. Hypothèses (explicites)

1. Les seuils de 30 000 et 50 000 DH s'appliquent au **plafond total demandé**, pas à l'écart avec le plafond initial.
2. « Avant la première décision » signifie avant la première **approbation ou le premier rejet**. Une demande de complément ou une recommandation n'empêche pas l'annulation par le client.
3. Au-delà de 30 000 DH, le conseiller ne peut ni approuver ni rejeter seul : il recommande (favorablement ou non) et le superviseur décide.
4. Un superviseur voit les demandes **recommandées** par un conseiller de **son équipe**. Le superviseur ne demande pas de complément.
5. La durée court à partir de l'horodatage d'application renvoyé par la banque (`activated_at`).
6. Un brouillon n'occupe pas le compte. Un seul brouillon est autorisé par compte, ce qui évite que des relances de l'agent multiplient les brouillons.
7. Un justificatif est contrôlé sur sa seule présence. Seules ses métadonnées sont conservées, pas son contenu.
8. Accéder au dossier d'un autre client renvoie **404** et non 403, pour ne pas révéler son existence. La tentative est auditée.
9. Dans la fiche client, un superviseur voit l'identité et le dossier des clients de son équipe, mais **seulement les demandes transmises** à son équipe ; un conseiller ne voit pas les brouillons.
10. L'agent est réservé au rôle client. L'historique de conversation n'est pas stocké côté serveur : le navigateur renvoie les 8 derniers échanges.

## 5. Limites connues

- Interface en français uniquement : le sélecteur de langue est en place, mais seul `fr.json` existe.
- Le client `bank-cli` (password grant) n'existe **que pour rejouer les scénarios** ; il faudrait le retirer en production. Keycloak tourne en `start-dev`.
- Les fautes injectées dans la banque simulée sont globales (pas par compte). La banque simulée tourne en un seul réplica.
- Pas de notification push : le détail se rafraîchit toutes les 3 s pendant une activation, et les listes à la demande.
- La boucle de complément est pilotée par le conseiller. La modification du dossier client (statut incomplet) est hors périmètre ; elle se ferait côté back-office.
- Le mode Gemini réel n'est pas couvert par la CI (il faut une clé). Le contrat outils et protocole est couvert via le mock et des faux fournisseurs malveillants ou défaillants.

## 6. Écarts assumés par rapport au front MA_CRM

- **Authentification** : `keycloak-angular` 22 (`provideKeycloak`, PKCE, rafraîchissement automatique, intercepteur bearer limité à `/api/v1/`), jeton en mémoire. MA_CRM utilise un JWT maison stocké dans `localStorage`.
- **Pas de SSR** : la redirection OIDC est incompatible avec le rendu serveur, et le SSR n'apporte rien à un back-office.
- Angular 22 au lieu de 18.2 : composants autonomes en `OnPush`, état en signals (`signal`, `computed`, `input`, `httpResource`), détection de changements **zoneless**, interceptors et guards fonctionnels, builder esbuild, tests Vitest. Noms de fichiers selon le guide de style actuel (`client-home.ts`). PrimeNG et `openai` côté navigateur ne sont pas repris, car la clé ne doit jamais quitter le serveur.

## 7. Temps consacré

_À compléter par le candidat._

## Structure

```
backend/        FastAPI : app/domain (règles, transitions), services, agent, api, worker, tests
bank_sim/       banque simulée (idempotente, injection de pannes)
frontend/       Angular 22 (style MA_CRM)
keycloak/       realm importé au démarrage (généré par scripts/generate_realm.py)
monitoring/     Prometheus (scrape DNS + alertes), Grafana (datasource + dashboard)
gateway/        nginx : point d'entrée unique, round-robin vers les réplicas
scripts/        run_scenarios.py, generate_realm.py, generate_dashboard.py
docs/           workflow.md (diagramme), architecture.md
```
