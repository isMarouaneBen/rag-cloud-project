# rag-cloud-project — Pipeline d'évaluation d'un système RAG dans le cloud

Mini-projet du module **Cloud / DevOps / MLOps / DataOps 2026-2027**, sujet n° 33 *« Évaluation d'un système RAG »*.

**Équipe** : Marouane BEN HADDOU, Amine EL GARDOUME — **Deadline** : 6 décembre 2026

## Idée

Un petit RAG (Ollama `qwen2.5:3b`, embeddings `bge-m3`, Chroma, LangChain) sur un corpus marocain public, et surtout un **pipeline MLOps d'évaluation** autour :

- jeu de questions avec réponses de référence ;
- métriques **RAGAS** + latence ;
- suivi d'expériences **MLflow** ;
- **quality gate** GitHub Actions qui fait échouer la CI si la qualité baisse ;
- rapport d'**analyse d'erreurs** automatique ;
- exécution dans le cloud (VM Terraform + Docker Compose + runner self-hosted).

👉 Proposition complète, architecture, calendrier et **décision à prendre avant le 19 novembre** : [`docs/PROPOSAL.md`](docs/PROPOSAL.md)

## Démarrage rapide (local)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -e ".[dev]"
docker compose up -d                                 # Ollama + MLflow (http://localhost:5000)
docker compose exec ollama ollama pull qwen2.5:3b
docker compose exec ollama ollama pull bge-m3
rageval --help
pytest
```

## Structure

```
configs/            rag.yaml (paramètres RAG), gate.yaml (seuils du quality gate)
data/corpus/        textes bruts par corpus
data/questions/     questions + réponses de référence (jsonl)
src/rageval/        ingest, rag, evaluate, gate, error_analysis, cli
tests/              tests unitaires (LLM mocké)
infra/terraform/    VM cloud + cloud-init
.github/workflows/  ci.yml (lint + tests), eval.yml (évaluation + gate)
```
