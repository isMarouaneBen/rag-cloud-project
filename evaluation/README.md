# Évaluation

- `configs/A.yaml`, `configs/B.yaml` : les deux configurations comparées (§6.2) ; elles ne nomment
  aucun modèle, seulement un profil `providers:`
- `providers/` : profils fournisseurs interchangeables (ADR-004) — `local.yaml` (Ollama),
  `openai-compatible.yaml` (vLLM, LM Studio, LiteLLM), `openai.yaml`, `azure.yaml` (production).
  Remplacement par `--providers` ou `EKI_PROVIDERS` ; un index par profil d'embeddings.
- `gate.yaml` : seuils du quality gate (§6.4)
- `golden_set.csv` (J7), `run_eval.py` (J7), `reports/` (J7-J8)

Depuis ADR-003 : A reste dense ; B active l'hybride + rewriting + reranking et conserve son
découpage différent. `configs/production.yaml` réutilise le snapshot A pour isoler les effets
du retrieval. Prévoir les ablations dense / hybride seul / hybride + rewriting / pipeline
complet, avec Recall@k, MRR/nDCG, fidélité, citations, abstention, fuite ACL, latence et coût.
Les résultats des tests simulés ne constituent pas un benchmark des modèles Azure.
