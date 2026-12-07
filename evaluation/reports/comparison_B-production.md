# Comparatif B / production (A = B, B = production)

- **A** (live-B-38-judge) — mode `live:azure:embeddings+azure:chat`
- **B** (live-production-38-judge) — mode `live:azure:embeddings+azure:chat`

![Qualité A vs B](comparison_AB.svg)

## Métriques

| Métrique | A | B | Δ (B−A) | Gagnant |
|---|---|---|---|---|
| faithfulness | 0.929 | 1.000 | 0.071 | B |
| answer_relevancy | 0.937 | 0.918 | -0.019 | A |
| context_precision | 1.000 | 1.000 | 0.000 | — |
| citation_accuracy | 1.000 | 1.000 | 0.000 | — |
| abstention_accuracy | 1.000 | 1.000 | 0.000 | — |
| acl_leaks | 0 | 0 | 0 | — |
| latency_p50_ms | 3772 | 3952 | 180 | A |
| latency_p95_ms | 5358 | 5280 | -78 | B |
| tokens_total | 52198 | 55594 | 3396 | A |

## Analyse d'erreurs

| Catégorie | A | B |
|---|---|---|
| correct | 20 | 20 |
| correct_abstention | 16 | 16 |
| off_topic | 0 | 0 |
| retrieval_miss | 0 | 0 |
| over_abstention | 2 | 2 |
| hallucination | 0 | 0 |
| acl_leak | 0 | 0 |
| **fautes / taux** | 0 (0.0) | 0 (0.0) |

## Significativité (questions appariées)

| Métrique | n | Δ (B−A) | IC 95 % (bootstrap) | Établi ? |
|---|---|---|---|---|
| faithfulness | 20 | +0.071 | [+0.000 ; +0.193] | non (0 dans l'IC) |
| answer_relevancy | 20 | -0.019 | [-0.051 ; +0.011] | non (0 dans l'IC) |
| context_precision | 20 | +0.000 | [+0.000 ; +0.000] | non (0 dans l'IC) |

Réponse vs abstention (sourçables, McNemar exact) : répondu par A seul = 0, par B seul = 0, p = 1.000.

## Recommandation (provisoire)

Configuration **A** — victoires qualité A=1 / B=1, taux de fautes A=0.0 / B=0.0.

> Heuristique automatique. Le choix final, justifié, est dans `docs/J8-benchmark.md`.
