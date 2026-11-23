> **Historique** — remplacé le 23/11/2026 par le cahier des charges v2 « Enterprise Knowledge Intelligence » ; voir `docs/ADR-001-cadrage-v2.md` et `docs/TASKS.md`.

# Proposition de projet : Pipeline d'évaluation d'un système RAG dans le cloud

**Module** : Cloud / DevOps / MLOps / DataOps 2026-2027
**Équipe** : Marouane BEN HADDOU, Amine EL GARDOUME
**Sujet choisi** : n° 33 — *Évaluation d'un système RAG* (MLOps, niveau D)
**Date limite du projet** : 6 décembre 2026

---

## 1. Sujet officiel (extrait du fichier des 44 sujets)

> **Objectif** : construire un petit système de génération augmentée par recherche (RAG) et évaluer ses réponses.
> **Outils** : Python, LangChain ou LlamaIndex, Chroma/FAISS, RAGAS.
> **Remarques** : corpus local et modèles/API selon quotas.
> **Livrables attendus** : jeu de questions, mesures de qualité, latence et analyse d'erreurs.

## 2. Notre lecture du sujet

Le RAG lui-même reste volontairement **simple** : un corpus texte, un découpage en chunks, des embeddings, une base vectorielle Chroma et un petit LLM local. La valeur du projet est le **pipeline d'évaluation MLOps** autour de ce RAG :

1. un jeu de 50 questions avec réponses de référence ;
2. des métriques RAGAS (faithfulness, answer relevancy, context precision, context recall, answer correctness) et de latence ;
3. un suivi d'expériences MLflow pour comparer les configurations (taille de chunk, top-k, modèle d'embedding, prompt) ;
4. un **quality gate** en CI : GitHub Actions échoue si les métriques passent sous un seuil ;
5. un rapport d'analyse d'erreurs automatique (pires questions, erreur de retrieval vs hallucination) ;
6. le tout exécuté **dans le cloud** sur une VM provisionnée par Terraform.

## 3. Choix du corpus — DÉCISION ATTENDUE D'AMINE AVANT LE 19 NOVEMBRE 2026

Nous voulons un cas d'usage **marocain et réaliste**, avec un texte public, propre et facile à ingérer, pour ne pas perdre de temps sur le RAG.

| Option | Cas d'usage | Corpus | Langue | Facilité | Points forts | Points faibles |
|---|---|---|---|---|---|---|
| **A (défaut)** | Assistant RH sur le droit du travail marocain | Code du travail (loi 65-99), ~590 articles numérotés | FR | Facile : structure par article | Cas professionnel sérieux, réponses de référence exactes, retrieval multi-articles intéressant | Français : le petit modèle est un peu moins bon qu'en anglais |
| B | Assistant citoyen sur les démarches administratives | Pages de procédures idarati.ma (CIN, passeport, permis, création d'entreprise) | FR / AR | Moyenne : scraping léger | Le chatbot e-gov que tout ministère veut | Pages hétérogènes, nettoyage à prévoir |
| C | Assistant civique sur la Constitution | Constitution de 2011, traduction anglaise (constituteproject.org), 180 articles | EN | Très facile | Texte très propre, le modèle est meilleur en anglais | Cas d'usage moins « métier » |

**Règle** : si aucune décision n'est inscrite dans la section 9 avant le **19 novembre 2026**, l'option **A (Code du travail)** est retenue automatiquement.

## 4. Architecture

```
                 ┌──────────────── GitHub ────────────────┐
  push / PR ───► │ ci.yml : ruff + pytest (runner GitHub)  │
                 │ eval.yml : runner self-hosted sur la VM ─┼──┐
                 └─────────────────────────────────────────┘  │
                                                              ▼
┌──────────────── VM cloud (Terraform + cloud-init, Docker Compose) ────────────────────────┐
│  ollama (qwen2.5:3b, bge-m3)    mlflow server (sqlite + ./mlruns)    github-actions-runner │
│                                                                                            │
│  package Python `rageval`                                                                  │
│   ingest ──► chunk ──► embed ──► Chroma ──► retrieve(top-k) ──► generate (qwen2.5:3b)      │
│                                                                                            │
│   evaluate : data/questions/*.jsonl ──► RAG ──► RAGAS + latence p50/p95                    │
│              ──► run MLflow (params : chunk_size, top_k, embed_model, llm ; métriques)      │
│              ──► gate : seuils / régression vs baseline ──► exit 1 fait échouer le workflow │
│              ──► error_analysis : pires N questions, retrieval-miss vs hallucination        │
│                  ──► reports/eval_<run_id>.md (artefact du workflow)                        │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

Tout tourne aussi en local avec le même `docker compose up` : la VM n'est que l'hôte « cloud ». L'API RAG n'est **pas** exposée publiquement ; seul le pipeline d'évaluation s'exécute dans le cloud.

### Stack

| Brique | Choix | Justification |
|---|---|---|
| LLM (génération **et** juge RAGAS) | Ollama, `qwen2.5:3b` | Gratuit, local, meilleur petit modèle multilingue (français). Limite assumée : juge bruité, documenté dans le rapport |
| Embeddings | Ollama, `bge-m3` (alternative `nomic-embed-text` pour l'anglais) | Multilingue, gratuit |
| Base vectorielle | Chroma (embarquée, persistée sur disque) | Zéro infra |
| Orchestration | LangChain | Requis par les wrappers RAGAS (`ChatOllama`, `OllamaEmbeddings`) |
| Évaluation | RAGAS | Imposé par le sujet |
| Suivi d'expériences | MLflow | Open source, listé dans les outils gratuits du module |
| CI/CD | GitHub Actions (runner hébergé pour lint/tests, runner self-hosted sur la VM pour l'évaluation) | Quotas gratuits |
| Cloud | **Oracle Cloud Free Tier** Ampere A1 (4 OCPU, 24 Go RAM, gratuit) ; repli AWS EC2 `t3.large` sur crédits étudiants | Listé dans les outils gratuits du module ; Terraform + cloud-init rendent le choix du fournisseur interchangeable |
| Conteneurs | Docker, Docker Compose | Reproductibilité local = cloud |

## 5. Plan d'expériences (suivies dans MLflow)

| Variable | Valeurs |
|---|---|
| chunk_size | 256 / 512 / 1024 tokens |
| top_k | 3 / 5 |
| embedding | bge-m3 vs nomic-embed-text |
| prompt | strict (« réponds uniquement à partir du contexte ») vs libre |

Métriques par run : les 5 métriques RAGAS, latence p50/p95 par question, nombre de tokens générés.
Jeu de questions : 50 questions (25 chacun) couvrant recherche simple, multi-articles, et questions hors périmètre (pour mesurer refus et hallucination).

## 6. Livrables finaux

- `data/questions/<corpus>.jsonl` : jeu de questions avec réponses de référence
- Runs MLflow comparant les configurations + tableau de synthèse
- Workflow GitHub Actions avec quality gate démontré (un run qui passe, un run qui échoue)
- `reports/` : rapport d'analyse d'erreurs et de latence généré automatiquement
- Infrastructure Terraform + Docker Compose reproductible
- Rapport final + soutenance + courte démo vidéo

## 7. Calendrier

| Semaine | Dates | Objectifs |
|---|---|---|
| 1 | 15-21 nov. | Proposition validée ; décision corpus (19 nov.) ; squelette du dépôt ; corpus téléchargé et ingéré ; 50 questions rédigées ; RAG de base fonctionnel en local |
| 2 | 22-28 nov. | Évaluation RAGAS + MLflow ; grille d'expériences ; VM Terraform + cloud-init ; runner self-hosted ; `eval.yml` vert dans le cloud |
| 3 | 29 nov. - 5 déc. | Quality gate ; analyse d'erreurs ; analyse de latence ; rapport, slides, démo ; Grafana seulement s'il reste du temps |

## 8. Répartition proposée

| Marouane | Amine |
|---|---|
| Infra Terraform, Docker Compose, runner self-hosted | Collecte et nettoyage du corpus |
| MLflow, quality gate, workflows GitHub Actions | Jeu de questions et réponses de référence |
| Rapport : partie cloud / MLOps | Configuration RAG, analyse d'erreurs |
| | Rapport : partie RAG / évaluation |

Chacun relit les PR de l'autre. Travail sur des branches, merge sur `main` par PR.

## 9. Décision (à remplir par Amine via une Pull Request)

> Ouvrir une PR qui modifie uniquement cette section, puis la fusionner. Date limite : **19 novembre 2026**.

- **Option retenue** : _(A / B / C)_
- **Commentaires ou modifications souhaitées sur l'architecture** :
- **Accord sur la répartition** : _(oui / à ajuster)_
- **Date** :

Sans réponse au 19 novembre 2026, l'option **A — Code du travail** est appliquée.
