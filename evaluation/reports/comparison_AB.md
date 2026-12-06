# Comparatif A/B

- **A** (live-A-38) — mode `live:azure:embeddings+azure:chat`
- **B** (live-B-38) — mode `live:azure:embeddings+azure:chat`

![Qualité A vs B](comparison_AB.svg)

## Métriques

| Métrique | A | B | Δ (B−A) | Gagnant |
|---|---|---|---|---|
| faithfulness | 0.976 | 0.975 | -0.001 | A |
| answer_relevancy | 0.843 | 0.915 | 0.073 | B |
| context_precision | 0.976 | 1.000 | 0.024 | B |
| citation_accuracy | 1.000 | 1.000 | 0.000 | — |
| abstention_accuracy | 0.938 | 0.938 | 0.000 | — |
| acl_leaks | 0 | 0 | 0 | — |
| latency_p50_ms | 916 | 3460 | 2544 | A |
| latency_p95_ms | 1656 | 4632 | 2976 | A |
| tokens_total | 14015 | 52322 | 38307 | A |

## Analyse d'erreurs

| Catégorie | A | B |
|---|---|---|
| correct | 21 | 20 |
| correct_abstention | 15 | 15 |
| off_topic | 0 | 0 |
| retrieval_miss | 0 | 0 |
| over_abstention | 1 | 2 |
| hallucination | 1 | 1 |
| acl_leak | 0 | 0 |
| **fautes / taux** | 1 (0.0263) | 1 (0.0263) |

## Significativité (questions appariées)

| Métrique | n | Δ (B−A) | IC 95 % (bootstrap) | Établi ? |
|---|---|---|---|---|
| faithfulness | 0 | n/a | scores par question absents | — |
| answer_relevancy | 0 | n/a | scores par question absents | — |
| context_precision | 0 | n/a | scores par question absents | — |

Réponse vs abstention (sourçables, McNemar exact) : répondu par A seul = 1, par B seul = 0, p = 1.000.

## Recommandation (provisoire)

Configuration **B** — victoires qualité A=1 / B=2, taux de fautes A=0.0263 / B=0.0263.

> Heuristique automatique. Le choix final, justifié, est dans `docs/J8-benchmark.md`.
