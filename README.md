# Enterprise Knowledge Intelligence — Secure RAG & Automated Evaluation (Azure)

Projet du module **Cloud / DevOps / MLOps / DataOps 2026-2027**, référentiel MLOps-D « Évaluation d'un système RAG ».
**Équipe** : Marouane BEN HADDOU, Amine EL GARDOUME · **Cahier des charges** : v2.0 du 23/11/2026 (14 jours, 200 USD de crédits Azure).

Assistant documentaire d'une entreprise fictive : réponses **citées** fondées uniquement sur les documents
**autorisés** (périmètres `public` / `it` / `rh`, filtrage côté serveur), abstention quand la preuve manque,
benchmark **RAGAS** de deux configurations, **quality gate** CI et déploiement Azure léger.

- Backlog jour par jour : [`docs/TASKS.md`](docs/TASKS.md)
- Écarts assumés par rapport au cahier (PydanticAI, Ollama local, hexagonal, pas de MLflow) : [`docs/ADR-001-cadrage-v2.md`](docs/ADR-001-cadrage-v2.md)
- Déploiement Azure Terraform + Ansible : [`docs/ADR-002-deployment-terraform-ansible.md`](docs/ADR-002-deployment-terraform-ansible.md) et [`infra/README.md`](infra/README.md)

## Démarrage local

Préparer d'abord les documents dans `data/corpus/<scope>/` selon
[`data/corpus/README.md`](data/corpus/README.md) : le corpus de démonstration est prévu en J2.
Exécuter les commandes depuis la racine du dépôt.

```bash
py -3.13 -m venv .venv && .venv\Scripts\activate        # Linux/macOS : python3.13 -m venv .venv && source .venv/bin/activate
pip install -e "backend[dev]"
ollama pull qwen2.5:7b-instruct && ollama pull bge-m3     # nécessite Ollama en cours d'exécution
eki ingest --config evaluation/configs/A.yaml             # construit data/index/A à partir de data/corpus
eki ask "Comment me connecter au VPN ?" --role it --config evaluation/configs/A.yaml
```

Avec Ollama dans Docker : `docker compose up -d ollama`, puis
`docker compose exec ollama ollama pull qwen2.5:7b-instruct` et
`docker compose exec ollama ollama pull bge-m3` pour télécharger les modèles.

## Déploiement Azure

L'infrastructure est décrite dans `infra/` : Terraform (resource group, ACR, Blob `corpus`/`index`,
Container Apps environment, Azure OpenAI, Key Vault, identités, budget) et Ansible (bootstrap,
plan, apply, smoke, destroy). Commandes et limites dans [`infra/README.md`](infra/README.md).
L'API et son Container App ne sont pas encore déployés (J4/J11).

Tests et lint depuis la racine (aucun serveur de modèle nécessaire) :
`python -m pytest -c backend/pyproject.toml tests -q` et `ruff check backend tests`.

Le fournisseur de modèle est une simple chaîne : `EKI_LLM_MODEL=ollama:qwen2.5:7b-instruct` (défaut),
`azure:<deployment>`, `openai:<model>`. Idem `EKI_EMBEDDING_MODEL=ollama:bge-m3`.
Priorité de configuration : options CLI > variables `EKI_*` > `.env` > YAML > valeurs par défaut.
Après un changement de modèle d'embeddings, reconstruire l'index avec ce même modèle.

## Structure

```
backend/eki/            package Python (architecture hexagonale)
  domain/               modèles §4.1/§5.3, ports, ACL, chunking, quality gate, services (ingestion, retrieval, qa)
  adapters/             llm (PydanticAI), embeddings (Ollama, fake), index (FAISS), parsers (md/txt/pdf), storage
  api/                  FastAPI (J4-J5)
  cli.py                eki ingest | search | ask | gate
data/corpus/<scope>/    documents synthétiques par périmètre ; data/index/<version>/ snapshots FAISS + manifest
evaluation/             configs A/B, gate.yaml, golden_set.csv (J7), run_eval.py (J7), reports/
ingestion/              build_index.py (J3)
frontend/               React/Vite (J6)
infra/                  Terraform + Ansible (Azure OpenAI, Blob, Container Apps) — voir infra/README.md
tests/                  pytest, LLM et embeddings simulés
docs/                   ADR, backlog, architecture, proposition initiale (historique)
```
