# ADR-001 — Cadrage v2 : écarts entre le cahier des charges et nos choix

**Date** : 23 novembre 2026 · **Statut** : accepté · **Auteurs** : Marouane, Amine

## Contexte

Le cahier des charges v2.0 (« Enterprise Knowledge Intelligence — Secure RAG & Automated
Evaluation sur Microsoft Azure », 14 jours, 200 USD de crédits) remplace la proposition initiale
(`docs/PROPOSAL.md`, Code du travail + Chroma + LangChain + MLflow + OCI). Ce document consigne les
points où nous nous écartons volontairement du cahier, et pourquoi.

## Décisions

| Sujet | Cahier des charges | Notre choix | Raison |
|---|---|---|---|
| Orchestration LLM | LangChain / LlamaIndex | **PydanticAI** | Contrats Pydantic natifs (déjà imposés pour l'API), `TestModel`/`FunctionModel` pour des tests sans réseau, changement de fournisseur par une simple chaîne `provider:model`. Le référentiel MLOps-D cite LangChain comme exemple, pas comme obligation. |
| Modèle LLM | Azure Foundry (si quota) | **Ollama local pour l'instant** (`qwen2.5:7b-instruct`), interface interchangeable | Aucune dépense tant que le quota Azure n'est pas vérifié. Correspond au **Fallback C** du cahier (§12.1). Passage à `azure:<deployment>` = une variable d'environnement. |
| Embeddings | Azure si possible | **bge-m3 via Ollama**, port `EmbedderPort` | Même logique ; **Fallback B** possible (embeddings locaux + génération Azure). |
| Index vectoriel | FAISS | FAISS, un `IndexFlatIP` par périmètre + `manifest.json` | Conforme. Snapshot en lecture seule copié dans l'image Docker. |
| Suivi d'expériences | non exigé (MLflow en extension) | **Pas de MLflow** ; rapports CSV/JSON commités dans `evaluation/reports/` | Un service de moins ; reproductibilité par Git (OBJ-07). |
| Corpus | 30–60 docs publics ou synthétiques | **Synthétique**, entreprise marocaine fictive, FR, 3 périmètres | Contrôle total des scopes et des cas pièges ; aucune donnée réelle. |
| Architecture code | `backend/app/` + `ingestion/` séparés | **Hexagonale** dans un seul package `backend/eki` (domaine → ports → adaptateurs) | Le domaine (ACL, chunking, QA, gate) est testable sans FAISS ni LLM ; les adaptateurs Azure se branchent sans toucher au domaine. |
| Python | non précisé | **3.13** (local, CI, Docker) | Roues disponibles pour faiss-cpu, pydantic-ai, ragas. |

## Plan B modèle (à écrire noir sur blanc, §8.1 et §12.1)

1. **J1** : vérifier sur le portail Azure le type d'abonnement, le crédit restant, la date de fin
   des crédits, et si un modèle chat + un modèle embeddings sont déployables dans la région choisie.
2. **Si quota OK** (Fallback A) : `EKI_LLM_MODEL=azure:<deployment>` et `EKI_EMBEDDING_MODEL=azure:<deployment>`
   (adaptateur embeddings Azure à écrire en J11, ~50 lignes, même port).
3. **Si seul le chat est disponible** (Fallback B) : embeddings bge-m3 calculés localement lors de
   l'ingestion, index empaqueté dans l'image ; la requête à l'exécution nécessite un embedder dans le
   conteneur → utiliser le même modèle via un endpoint embeddings séparé, ou reconstruire tout
   l'index avec le modèle ONNX CPU retenu pour les requêtes. Des dimensions identiques ne suffisent
   pas à rendre deux modèles compatibles. À trancher en J11.
4. **Si aucun modèle Azure** (Fallback C, **notre situation par défaut**) : génération et embeddings
   via Ollama en local pour la démo ; sur Azure, l'API, les documents Blob, les logs et les tests ACL
   restent déployés ; le rapport indique honnêtement que la génération n'est pas cloud.
5. **Si Container Apps échoue** (Fallback D) : démo Docker locale reproductible + scripts Azure.

## Conséquences

- `docs/PROPOSAL.md` reste comme historique ; `docs/TASKS.md` est le backlog de référence.
- Toute nouvelle dépendance à un fournisseur passe par un port dans `backend/eki/domain/ports.py`.
