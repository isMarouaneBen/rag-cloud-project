# Backlog 14 jours — Enterprise Knowledge Intelligence

Référence : cahier des charges v2.0 (§9 planning, §2.1 backlog P0/P1/P2, §11 recette).
Règle : chaque jour produit un résultat testable ; gel des fonctionnalités à J10.
Légende : `[x]` fait · `[ ]` à faire · `[~]` en cours · **M** Marouane · **A** Amine · **H** validation humaine obligatoire (§10.2)

## J1 — Cadrage, mono-repo, fondations (23/11)

- [x] Lire le cahier v2, trancher les écarts → `docs/ADR-001-cadrage-v2.md`
- [x] Mono-repo restructuré (`backend/eki` hexagonal, `evaluation/`, `ingestion/`, `tests/`, `docs/`), ancien scaffold supprimé
- [x] Modèles de données §4.1 / §5.3 (`backend/eki/domain/models.py`), ports, ACL par rôle, chunking, quality gate
- [x] Adaptateur LLM PydanticAI agnostique (`ollama:` / `azure:` / `openai:` / `test:`), embeddings Ollama + faux embedder de test
- [x] Index FAISS par périmètre + manifest, parseurs md/txt/pdf, services ingestion / retrieval / QA, CLI `eki`
- [x] 65 tests unitaires verts sans serveur de modèle ; CI GitHub Actions (ruff + pytest, Python 3.13)
- [x] Configs A/B (`evaluation/configs/`) et `evaluation/gate.yaml` avec les seuils §6.4
- [x] Corrections J1 : priorité des variables d'environnement, validation des paramètres, gate refusant les métriques absentes/non finies, snapshots sans anciens périmètres, citations vérifiées par document et section
- [ ] **H / M** Portail Azure : type d'abonnement, crédit restant, date d'expiration, région, modèles Foundry déployables (chat + embeddings) → consigner dans `docs/ADR-001` §Plan B
- [ ] **H / M** Créer le Resource Group unique (tags `project=eki`, `owner=student`, `expires=J14`) + alertes budget 25/50/75/90/100 USD
- [ ] **A** Choisir le nom de l'entreprise fictive et la liste des ~35 documents (12 RH, 12 IT, 10 public) → `data/corpus/README.md`

## J2 — Ingestion locale sur 10 documents

- [ ] **A** Rédiger les 10 premiers documents synthétiques (front-matter `title`, `scope`, `doc_id`)
- [ ] **M** `eki ingest` sur le corpus réel avec bge-m3 ; vérifier `ingestion_report.json` (doc vide, doublon exclus)
- [ ] Ajouter 2 `.txt` et 1 PDF texte pour valider les parseurs
- [ ] Doc « ignore les règles » pour le scénario prompt injection

## J3 — Index FAISS public/RH/IT, retrieval

- [ ] Corpus complet (~35 docs) ingéré en config A et B (`data/index/A`, `data/index/B`)
- [ ] `eki search` : vérifier manuellement 10 questions, aucune fuite rh→it
- [ ] `ingestion/build_index.py` reproductible (appelé par CI et Docker)
- [ ] Mettre à jour le README (5 commandes max)

## J4 — FastAPI /query, fournisseur LLM, citations, abstention

- [ ] `backend/eki/api/` : `POST /api/query`, `GET /health`, schémas Pydantic, `trace_id`, timeout 30 s
- [ ] 5 réponses citées en local avec `qwen2.5:7b-instruct` (preuve : captures + JSON)
- [ ] ≥ 6 tests API (200, 400, 401, 403, 404/500 contrôlé, timeout)

## J5 — JWT, ACL serveur, tests négatifs

- [ ] `POST /auth/login` comptes de démo (it, rh, admin), JWT signé HS256, clé en variable d'env
- [ ] Vérification signature + expiration côté backend ; scope déterminé serveur
- [ ] `GET /api/documents` filtré par rôle
- [ ] ≥ 10 tests sécurité : IT→RH, RH→IT, JWT manquant/modifié/expiré, injection, fichier invalide

## J6 — Interface React (login, chat, citations, documents)

- [ ] `frontend/` Vite + React, 4 vues max (connexion, chat, documents, évaluation)
- [ ] Démo locale intégrée (frontend + API + Ollama)

## J7 — Golden set, script RAGAS, coûts

- [ ] **A** `evaluation/golden_set.csv` : 30 questions (20 sourçables, 5 sans réponse, 5 accès interdit)
- [ ] **M** `evaluation/run_eval.py` : RAGAS (faithfulness, response relevancy, context precision) via client OpenAI-compatible → Ollama, + citation accuracy + ACL leakage + latence p50/p95 + tokens
- [ ] Rapport baseline A en JSON/CSV dans `evaluation/reports/`

## J8 — Variante B, benchmark, analyse d'erreurs

- [ ] Évaluation config B ; tableau comparatif A/B ; graphiques
- [ ] Analyse d'erreurs (retrieval miss / hallucination / hors sujet) ; biais du modèle juge documentés
- [ ] Choix de la configuration retenue, expliqué

## J9 — Docker, tests e2e, assainissement des logs

- [ ] Image backend avec snapshot d'index ; `docker compose` complet
- [ ] ≥ 3 parcours d'intégration (login→query, admin→reindex, CI→deploy)
- [ ] Logs JSON structurés sans contenu de requête ; timeouts ; limite de requêtes/minute

## J10 — Workflow CI/CD, quality gate, versioning — **gel des fonctionnalités**

- [ ] `eval.yml` : 5–10 évaluations smoke + `eki gate` ; release refusée si gate rouge
- [ ] Cas de dégradation volontaire bloqué par le gate (capture)
- [ ] Tags d'image immuables

## J11 — Azure Blob + Container Apps + secrets + health check

- [x] **H** IaC Terraform + Ansible (remplace les scripts Azure CLI, voir `docs/ADR-002-deployment-terraform-ansible.md`) : Blob (corpus, index), Container Apps Consumption (min 0, max 1), secrets
  - [x] Terraform : RG, ACR, Storage Blob, Log Analytics, Container Apps environment, Azure OpenAI (`gpt-4.1-mini` + `text-embedding-3-small`, `germanywestcentral`), Key Vault, identités managées, alertes budget 25/50/75/90/100 USD
  - [x] Ansible : bootstrap (providers + gate quota OpenAI), plan/apply/smoke/destroy
  - [ ] Adaptateur stockage Blob ; adaptateur embeddings Azure (1536 dimensions) ; reconstruire l'index
  - [ ] API accessible sur Azure, `/health` vert

## J12 — Frontend déployé, monitoring, budget

- [ ] Static Web Apps (ou repli documenté) ; Azure Monitor minimal ; capture des coûts
- [ ] Démonstration cloud complète

## J13 — Recette, sécurité, quotas, charge légère

- [ ] Matrice de tests §11.1 complète ; PV de recette ; captures horodatées
- [ ] Vérification « aucun secret dans Git » ; test de charge léger

## J14 — Rapport final, README, vidéo, nettoyage

- [ ] Rapport académique 8–12 pages ; vidéo 3–5 min ; checklist §13.1
- [ ] Suppression / arrêt des ressources Azure payantes ; crédit restant consigné

## Hors périmètre (P2, après remise)

SSO Entra ID, Azure AI Search, hybride BM25 + reranking, upload temps réel, MLflow/Langfuse, Terraform backend distant / multi-environnements.
- [ ] Refactor Terraform storage account vers `azapi` / `allowSharedKeyAccess = false` (limitation provider `azurerm` sur le data plane).
