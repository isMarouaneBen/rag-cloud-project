# Évaluation

- `configs/A.yaml`, `configs/B.yaml` : les deux configurations comparées (§6.2) ; elles ne nomment
  aucun modèle, seulement un profil `providers:`
- `providers/` : profils fournisseurs interchangeables (ADR-004) — `local.yaml` (Ollama),
  `openai-compatible.yaml` (vLLM, LM Studio, LiteLLM), `openai.yaml`, `azure.yaml` (production).
  Remplacement par `--providers` ou `EKI_PROVIDERS` ; un index par profil d'embeddings.
- `gate.yaml` : seuils du quality gate (§6.4)
- `golden_set.csv` : 38 questions étiquetées (22 sourçables, 8 sans réponse, 8 accès interdit ; G31–G38 sont adversariales),
  colonnes `id,category,question,role,expected_doc_ids,expected_scope,ground_truth,notes`
- `run_eval.py` : exécute le golden set via la vraie chaîne QA (`eki.runtime.answer`), calcule
  RAGAS (faithfulness, answer_relevancy, context_precision) + métriques déterministes
  (citation accuracy, taux de réponse, fuite ACL, latence p50/p95, tokens, coût, abstention) et
  écrit le rapport. `citation_accuracy` ignore les abstentions : `answer_rate` (part des questions
  sourçables réellement répondues) empêche un système qui refuse tout de passer la porte.
  Le juge RAGAS est `judge_model` (par défaut le générateur, signalé `judge_is_generator` : biais
  d'auto-évaluation) ; ses tokens sont comptés et `cost_usd` vient de la table `pricing` du profil
  fournisseur (absent si un modèle facturé n'a pas de prix, jamais un faux 0).
  Les scores par question sont gardés dans le rapport (`ragas`). Une réponse que le juge ne peut
  pas noter (NaN) sort des trois moyennes, est marquée `ragas_failed` et comptée dans
  `ragas_judge_failures`, que `gate.yaml` plafonne à 2. Cas connu : le filtre de contenu Azure
  bloque (400) tout appel dont le contexte contient la fixture `PUB-INJECTION-001`, ce que la
  recherche hybride de `production` remonte sans doute pour G31 (échec de la release du 06/12).
  Les scorers déterministes sont dans `eki.domain.eval_metrics` (purs, testés hors réseau).
- `reports/` : artefacts `report_<tag>.json` (riche), `metrics_<tag>.json` (plat, lu par `eki gate`),
  `report_<tag>.csv` (une ligne/question)
- `compare.py` (J8) : lit `report_A`/`report_B`, écrit `comparison_AB.{md,json,csv,svg}` (tableau
  comparatif, graphique à barres groupées et recommandation). Taxonomie d'erreurs par question dans
  `eki.domain.error_analysis` (pure, testée). Méthode et choix de config : [`../docs/J8-benchmark.md`](../docs/J8-benchmark.md).

Dépendances d'évaluation : `pip install -e "backend[dev,eval]"` (ragas, datasets, pandas) ; le juge
RAGAS a besoin d'un wrapper langchain selon le fournisseur (`langchain-ollama` en local,
`langchain-openai` pour OpenAI/Azure). Recette complète : [`../docs/J7-evaluation.md`](../docs/J7-evaluation.md).

```bash
python evaluation/run_eval.py --offline --tag A-offline --skip-tests   # plomberie CI, sans réseau
python evaluation/run_eval.py --config evaluation/configs/A.yaml \
    --providers evaluation/providers/local.yaml --index data/index/local-A --tag A   # baseline A (Ollama)
eki gate evaluation/reports/metrics_A.json                              # applique le quality gate
```

Depuis ADR-003 : A reste dense ; B active l'hybride + rewriting + reranking et conserve son
découpage différent. `configs/production.yaml` réutilise le snapshot A pour isoler les effets
du retrieval. Prévoir les ablations dense / hybride seul / hybride + rewriting / pipeline
complet, avec Recall@k, MRR/nDCG, fidélité, citations, abstention, fuite ACL, latence et coût.
Les résultats des tests simulés ne constituent pas un benchmark des modèles Azure.
