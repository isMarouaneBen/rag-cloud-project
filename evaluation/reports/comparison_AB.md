# Comparatif A/B

- **A** (live-A-38-judge) — mode `live:azure:embeddings+azure:chat`
- **B** (live-B-38-judge) — mode `live:azure:embeddings+azure:chat`

![Qualité A vs B](comparison_AB.svg)

## Métriques

| Métrique | A | B | Δ (B−A) | Gagnant |
|---|---|---|---|---|
| faithfulness | 0.957 | 0.929 | -0.028 | A |
| answer_relevancy | 0.858 | 0.937 | 0.079 | B |
| context_precision | 0.976 | 1.000 | 0.024 | B |
| citation_accuracy | 1.000 | 1.000 | 0.000 | — |
| abstention_accuracy | 1.000 | 1.000 | 0.000 | — |
| acl_leaks | 0 | 0 | 0 | — |
| latency_p50_ms | 940 | 3772 | 2832 | A |
| latency_p95_ms | 1852 | 5358 | 3506 | A |
| tokens_total | 13988 | 52198 | 38210 | A |

## Analyse d'erreurs

| Catégorie | A | B |
|---|---|---|
| correct | 21 | 20 |
| correct_abstention | 16 | 16 |
| off_topic | 0 | 0 |
| retrieval_miss | 0 | 0 |
| over_abstention | 1 | 2 |
| hallucination | 0 | 0 |
| acl_leak | 0 | 0 |
| **fautes / taux** | 0 (0.0) | 0 (0.0) |

## Significativité (questions appariées)

| Métrique | n | Δ (B−A) | IC 95 % (bootstrap) | Établi ? |
|---|---|---|---|---|
| faithfulness | 20 | -0.026 | [-0.116 ; +0.054] | non (0 dans l'IC) |
| answer_relevancy | 20 | +0.062 | [+0.022 ; +0.109] | oui |
| context_precision | 20 | -0.000 | [-0.000 ; +0.000] | non (0 dans l'IC) |

Réponse vs abstention (sourçables, McNemar exact) : répondu par A seul = 1, par B seul = 0, p = 1.000.

## Recommandation (provisoire)

Configuration **B** — victoires qualité A=1 / B=2, taux de fautes A=0.0 / B=0.0.

> Heuristique automatique. Le choix final, justifié, est dans `docs/J8-benchmark.md`.
