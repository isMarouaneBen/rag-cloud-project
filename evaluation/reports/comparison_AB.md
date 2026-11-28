# Comparatif A/B

- **A** (A-offline) — mode `offline-simulated`
- **B** (B-offline) — mode `offline-simulated`

![Qualité A vs B](comparison_AB.svg)

## Métriques

| Métrique | A | B | Δ (B−A) | Gagnant |
|---|---|---|---|---|
| faithfulness | n/a | n/a | n/a | — |
| answer_relevancy | n/a | n/a | n/a | — |
| context_precision | n/a | n/a | n/a | — |
| citation_accuracy | 0.000 | 0.000 | 0.000 | — |
| abstention_accuracy | 1.000 | 1.000 | 0.000 | — |
| acl_leaks | 0 | 0 | 0 | — |
| latency_p50_ms | 3 | 9 | 6 | A |
| latency_p95_ms | 4 | 14 | 10 | A |
| tokens_total | 7865 | 12000 | 4135 | A |

## Analyse d'erreurs

| Catégorie | A | B |
|---|---|---|
| correct | 0 | 0 |
| correct_abstention | 10 | 10 |
| off_topic | 0 | 0 |
| retrieval_miss | 8 | 6 |
| over_abstention | 12 | 14 |
| hallucination | 0 | 0 |
| acl_leak | 0 | 0 |
| **fautes / taux** | 8 (0.2667) | 6 (0.2) |

## Recommandation (provisoire)

Configuration **B** — victoires qualité A=0 / B=0, taux de fautes A=0.2667 / B=0.2.

> Heuristique automatique. Le choix final, justifié, est dans `docs/J8-benchmark.md`.
