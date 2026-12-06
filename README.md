# Enterprise Knowledge Intelligence — Secure RAG & Automated Evaluation (Azure)

Projet du module **Cloud / DevOps / MLOps / DataOps 2026-2027**, référentiel MLOps-D « Évaluation d'un système RAG ».
**Équipe** : Marouane BEN HADDOU, Amine EL GARDOUME · **Cahier des charges** : v2.0 du 23/11/2026 (14 jours, 200 USD de crédits Azure).

Assistant documentaire d'une entreprise fictive : réponses **citées** fondées uniquement sur les documents
**autorisés** (périmètres `public` / `it` / `rh`, filtrage côté serveur), abstention quand la preuve manque,
benchmark **RAGAS** de deux configurations, **quality gate** CI et déploiement Azure léger.

- Backlog jour par jour : [`docs/TASKS.md`](docs/TASKS.md)
- Cadrage initial (PydanticAI, hexagonal, pas de MLflow) : [`docs/ADR-001-cadrage-v2.md`](docs/ADR-001-cadrage-v2.md) ; les choix Ollama sont remplacés par ADR-002.
- Déploiement Azure Terraform + Ansible : [`docs/ADR-002-deployment-terraform-ansible.md`](docs/ADR-002-deployment-terraform-ansible.md) et [`infra/README.md`](infra/README.md)
- RAG avancé : [`docs/ADR-003-advanced-rag.md`](docs/ADR-003-advanced-rag.md) — FAISS + BM25, fusion RRF, reformulation, reranking et contexte borné.
- Fournisseurs de modèles interchangeables : [`docs/ADR-004-provider-profiles.md`](docs/ADR-004-provider-profiles.md) — profils YAML `evaluation/providers/` (Ollama local, serveur compatible OpenAI, OpenAI, Azure OpenAI).
- Démonstration sur VM plutôt que Container Apps : [`docs/ADR-005-deploiement-vm.md`](docs/ADR-005-deploiement-vm.md).
- Posture réseau (services PaaS publics, Entra ID comme périmètre, ce qu'il faudrait en production) : [`docs/ADR-006-posture-reseau.md`](docs/ADR-006-posture-reseau.md).
- Exploitation : [`docs/RUNBOOK.md`](docs/RUNBOOK.md) (SLO, alertes, requêtes Application Insights, livraison, retour arrière, secrets) ; menaces et mesures : [`docs/THREAT-MODEL.md`](docs/THREAT-MODEL.md).

## Démarrage local

Le corpus compte 35 documents synthétiques d'Atlas Nova Services (11 public, 12 RH, 12 IT),
inventoriés dans [`data/corpus/README.md`](data/corpus/README.md). Cinq commandes suffisent,
depuis la racine, après `py -3.13 -m venv .venv`, activation et `pip install -e "backend[dev]"` :

```bash
python ingestion/build_index.py --config evaluation/configs/A.yaml --out data/index/A   # index A (Azure, Entra ID)
eki ask "Comment me connecter au VPN ?" --role it --config evaluation/configs/A.yaml    # réponse citée ou abstention
eki serve --config evaluation/configs/A.yaml                                           # API + interface web sur http://127.0.0.1:8000
python ingestion/verify_day3.py --index data/index/A                                   # 10 questions, 3 rôles, 0 fuite ACL
python evaluation/run_eval.py --offline --skip-tests --tag ci                          # évaluation hors ligne (CI)
eki gate evaluation/reports/metrics_ci.json --gate-config evaluation/gate-offline.yaml --baseline evaluation/baselines/offline-A.json
```

La CI (`.github/workflows/ci.yml`) enchaîne lint + tests, l'évaluation hors ligne bloquée par
`evaluation/gate-offline.yaml` (fuite ACL, latence, régression d'abstention), les contrôles de
sécurité (pip-audit sur les verrous hachés `backend/requirements*.lock`, npm audit, gitleaks sur tout
l'historique, checkov sur Terraform avec les risques acceptés listés dans `.checkov.yaml`),
`terraform fmt/validate`, puis la construction de l'image Docker taguée par le SHA du commit et son
scan de vulnérabilités (Grype). Les actions GitHub et les images de base sont épinglées par SHA/digest
(mises à jour par Dependabot) ; la CI tourne aussi chaque semaine. La porte de release complète (RAGAS,
`evaluation/gate.yaml`) s'applique aux rapports Azure. L'image embarque un snapshot : le
construire avant `docker build` (`--out data/index/current`, ou `--build-arg INDEX_DIR=data/index/A`).
La release Azure (`.github/workflows/release.yml`, déclenchement manuel) rejoue une évaluation
live avec la porte complète et pousse l'image dans l'ACR seulement si elle est verte ; le cycle
complet est décrit dans [`infra/README.md`](infra/README.md#cicd-et-ragops) et
[`docs/CI-CD.md`](docs/CI-CD.md) (schéma, jobs, seuils, OIDC, déploiement par digest).

Les modèles ne sont pas nommés dans A/B mais dans un profil `evaluation/providers/*.yaml`
(ADR-004). En production, rien à faire : les configurations pointent sur `azure.yaml` et
l'endpoint vient de `.env` (copier `.env.example`, renseigner la sortie Terraform
`openai_endpoint`, puis `az login`). Pour travailler sans crédit cloud, ajouter
`--providers evaluation/providers/local.yaml` (Ollama : `qwen2.5:7b-instruct`, `bge-m3`) et un
dossier d'index dédié (`--out data/index/local-A` à la construction, `--index` à l'interrogation) :
un index n'est lisible qu'avec l'embedder qui l'a produit. Un serveur local compatible OpenAI
(vLLM, LM Studio) passe par `openai-compatible.yaml`. Hors réseau, `ingestion/verify_day2.py --offline`
et `ingestion/verify_day3.py --offline` valident ingestion et ACL avec un embedder simulé ; ils ne
mesurent ni Azure ni la qualité sémantique. `eki search "..." --role rh --config ...` affiche le
retrieval seul, sans modèle de génération.

### Interface web et API

`eki serve` expose `POST /auth/login`, `POST /api/query`, `GET /api/release` (ce qui est servi,
authentifié), les sondes `GET /health/live` et `GET /health/ready` (sans détail interne) et sert l'interface React
(connexion, chat) construite dans `frontend/dist` : `cd frontend && npm ci && npm run build`, puis
ouvrir http://127.0.0.1:8000. Le rôle vient du jeton JWT vérifié côté serveur, jamais du corps de
la requête. Dans `.env` : `EKI_ENV=dev` (comptes `it` / `rh` / `admin`, mots de passe `<rôle>-demo`)
et `EKI_JWT_SECRET` (≥ 32 caractères). Développement avec rechargement : `cd frontend && npm run dev`
(proxy vers l'API). Détails, codes d'erreur et variables : [`docs/J4-J6-api-frontend.md`](docs/J4-J6-api-frontend.md).

## Déploiement Azure

L'infrastructure est décrite dans `infra/` : Terraform (resource group, ACR, Blob `corpus`/`index`,
Container Apps environment, Azure OpenAI, Key Vault, identités, budget) et Ansible (bootstrap,
plan, apply, smoke, destroy, déploiement applicatif). Commandes et limites dans
[`infra/README.md`](infra/README.md).

La démonstration live tourne sur une VM Azure : `eki serve` (JWT HS256, ACL serveur, index
`data/index/A` construit avec `text-embedding-3-small`) sert l'API et le frontend React sur la
même origine HTTPS derrière nginx. [Ouvrir la démo](https://eki-backend-demo-amine.denmarkeast.cloudapp.azure.com/).
Déploiement applicatif : `ansible-playbook playbooks/40-deploy-backend.yml -e eki_vm_host=<vm>`
depuis `infra/ansible`. Le Container App reste une option Terraform désactivée par défaut
(`enable_container_app=false`) ; le choix de la VM est consigné dans
[`docs/ADR-005-deploiement-vm.md`](docs/ADR-005-deploiement-vm.md).

Swagger UI et `openapi.json` sont désactivés quand `EKI_ENV=prod`, sauf si `EKI_API_DOCS=true`
(non activé sur la démo). L'API journalise une ligne JSON par requête (avec `trace_id`, jamais la
question) et limite `/api/query` à `EKI_API_RATE_LIMIT_PER_MINUTE` requêtes par utilisateur (30).
[Schémas de l'architecture et du parcours des requêtes](docs/evidence/azure-architecture.html).

Tests et lint depuis la racine (aucun serveur de modèle nécessaire) :
`python -m pytest -c backend/pyproject.toml tests -q` et `ruff check backend tests ingestion`.
La CI construit un index simulé avec `ingestion/build_index.py` et rejoue la recette J3 hors réseau.

Le profil de production est `evaluation/providers/azure.yaml` (`azure:chat`, `azure:embeddings`,
ADR-002). Les profils Ollama et compatibles OpenAI servent au développement local ; ils ne
constituent pas un repli autorisé pour la recette. Les tests sont hors réseau.
Priorité de configuration : options CLI > variables `EKI_*` > `.env` > YAML de configuration >
YAML de profil fournisseur > valeurs par défaut.
Après un changement de modèle d'embeddings, reconstruire l'index avec ce même modèle.

## Pipeline RAG avancé

`evaluation/configs/production.yaml` active la recherche hybride FAISS/BM25, jusqu'à deux
reformulations, la fusion RRF et le reranking Azure sur des candidats déjà filtrés par rôle.
Le contexte est dédupliqué et borné ; les étapes en échec se dégradent vers la recherche
dense originale ou l'abstention. `A.yaml` reste la baseline dense pour comparaison.

Après ingestion de A, utiliser `eki ask "Comment me connecter au VPN ?" --role it
--config evaluation/configs/production.yaml --json` pour obtenir la réponse et `retrieval_trace`.
`eki search` avec cette configuration affiche les candidats hybrides sans réécriture/reranking.
La validation Azure réelle, le benchmark de qualité, l'API/JWT, le frontend et les contrôles
opérationnels restent nécessaires avant la production ; ce nom de configuration ne les certifie pas.

## Structure

```
backend/eki/            package Python (architecture hexagonale)
  domain/               modèles §4.1/§5.3, ports, ACL, chunking, quality gate, services (ingestion, retrieval, qa)
  adapters/             llm (PydanticAI + Entra ID), embeddings (Azure, tests), index (FAISS), parsers, storage (local, Azure Blob)
  api/                  FastAPI : /auth/login (JWT), /api/query, /api/release, sondes /health/*, frontend statique
  runtime.py            racine de composition partagée CLI/API (build_runtime, answer)
  cli.py                eki ingest | search | ask | serve | gate
data/corpus/<scope>/    documents synthétiques par périmètre ; data/index/<version>/ snapshots FAISS + manifest
evaluation/             configs A/B, gate.yaml, golden_set.csv (J7), run_eval.py (J7), reports/
ingestion/              verify_day2.py, create_demo_pdf.py ; build_index.py (J3)
frontend/               Vite + React + TypeScript : connexion, chat avec citations
infra/                  Terraform + Ansible (Azure OpenAI, Blob, Container Apps) — voir infra/README.md
tests/                  pytest, LLM et embeddings simulés
docs/                   ADR, backlog, architecture, proposition initiale (historique)
```
