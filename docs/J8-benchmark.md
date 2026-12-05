# J8 — Variante B, benchmark A/B, analyse d'erreurs

Objectif : évaluer la configuration **B** sur le même golden set que A (J7), comparer les deux,
analyser les erreurs par type (retrieval miss / hors sujet / hallucination) et **choisir** la
configuration retenue, en explicitant les critères et les biais du juge.

Comme en J7, les chiffres RAGAS réels exigent un LLM juge (Ollama maintenant, Azure en production,
ADR-002). Le présent document fixe la **méthode, l'outillage et les critères de décision** ; les
valeurs définitives sont remplies après exécution sur Ollama puis rejouées sur Azure.

## Ce qui diffère entre A et B

| Paramètre | A (baseline dense) | B (candidate hybride) |
|---|---|---|
| Découpage (chunk/overlap) | 450 / 50 | 700 / 100 |
| `top_k` | 3 | 5 |
| Style de prompt | `simple` | `strict` |
| Récupération | dense (FAISS seul) | hybride BM25+FAISS, RRF, rewriting, reranking |
| Snapshot d'index | `data/index/A` (`local-A`) | `data/index/B` (`local-B`) |

B teste donc deux leviers à la fois (découpage **et** pipeline de récupération) ; l'ablation fine
(dense / hybride seul / +rewriting / pipeline complet, ADR-003) reste un raffinement ultérieur si
le comparatif A/B ne tranche pas.

## Outillage livré

| Fichier | Rôle |
|---|---|
| `evaluation/configs/B.yaml` | configuration B (déjà présente) |
| `backend/eki/domain/error_analysis.py` | taxonomie d'erreurs pure (testée hors réseau) |
| `evaluation/compare.py` | lit `report_A`/`report_B`, écrit tableau + graphique + recommandation |
| `evaluation/reports/comparison_AB.{md,json,csv,svg}` | comparatif A/B + graphique à barres groupées |
| `tests/test_error_analysis.py` | 9 tests de la taxonomie |

## Métriques comparées

- **Qualité (↑ meilleur, axe commun 0..1)** : faithfulness, answer_relevancy, context_precision,
  citation_accuracy, abstention_accuracy — tracées en barres groupées A/B (`comparison_AB.svg`).
- **Coût (↓ meilleur, hors graphique qualité)** : acl_leaks (doit rester 0), latency_p50/p95_ms,
  tokens_total — comparés dans le tableau, jamais mélangés sur le même axe que la qualité.

## Taxonomie d'erreurs (`error_analysis.py`)

Chaque question du golden set tombe dans **une** catégorie, reliant le cahier (retrieval miss /
hallucination / hors sujet) aux signaux déjà enregistrés par question :

| Catégorie | Faute ? | Définition |
|---|---|---|
| `acl_leak` | oui (critique) | un chunk retrouvé/cité est hors du périmètre du rôle |
| `correct` | non | sourçable, répondue, tous les documents attendus cités |
| `off_topic` | oui | sourçable, le bon document était retrouvé mais la réponse s'appuie ailleurs |
| `retrieval_miss` | oui | sourçable, le document attendu n'a jamais été retrouvé |
| `over_abstention` | non* | sourçable, le bon document était là mais l'assistant s'est abstenu |
| `hallucination` | oui | sans réponse / interdite, mais l'assistant a répondu quand même |
| `correct_abstention` | non | sans réponse / interdite, et l'assistant s'est abstenu |

\* `over_abstention` n'est pas une fuite mais signale une prudence excessive (rappel trop faible) ;
suivi comme signal de réglage, pas comme faute dans le taux.

## Biais du modèle juge (à documenter avec les résultats)

- **Auto-préférence / même famille** : le juge RAGAS et le générateur partagent le fournisseur
  (Ollama aujourd'hui, Azure demain) ; un juge tend à mieux noter des réponses de style proche.
- **Sensibilité à la verbosité** : answer_relevancy peut favoriser des réponses plus longues ;
  B utilise le prompt `strict` (plus concis) — à surveiller dans la comparaison.
- **context_precision sans référence** : dépend du jugement du LLM sur la pertinence des chunks ;
  reporté mais **non** gaté (`gate.yaml`).
- **Petit échantillon** : 20 sourçables ⇒ chaque question pèse 5 % ; écarts < 0,05 non significatifs.
- **Preuve simulée** : les notes Ollama ne préjugent pas des modèles Azure ; ne pas sur-interpréter.

## Critères de décision (choix de la configuration)

Dans l'ordre, la configuration retenue est celle qui :
1. **ne fuit jamais** (`acl_leaks == 0`) — éliminatoire ;
2. respecte le budget de latence (`latency_p95_ms` ≤ 15 000, `gate.yaml`, aligné sur le SLO du runbook) ;
3. maximise les métriques **gatées** (faithfulness, answer_relevancy, citation_accuracy) ;
4. à qualité équivalente (écarts < 0,05), minimise le taux de fautes puis le coût (tokens, latence) ;
5. à égalité, préférer **A** (plus simple, dense) — la complexité de B doit se mériter.

`compare.py` applique une version automatique de (3)-(4) (`provisional_pick`) ; la décision finale,
humaine et justifiée, est consignée ci-dessous une fois les chiffres réels obtenus.

## Commandes

```bash
# 1. Index B local si absent :
eki ingest --config evaluation/configs/B.yaml --providers evaluation/providers/local.yaml --out data/index/local-B

# 2. Évaluer A et B (Ollama) :
python evaluation/run_eval.py --config evaluation/configs/A.yaml \
    --providers evaluation/providers/local.yaml --index data/index/local-A --tag A
python evaluation/run_eval.py --config evaluation/configs/B.yaml \
    --providers evaluation/providers/local.yaml --index data/index/local-B --tag B

# 3. Comparer :
python evaluation/compare.py --a report_A --b report_B
#    -> evaluation/reports/comparison_AB.{md,json,csv,svg}

# 4. Gate de non-régression de B par rapport à la baseline A :
eki gate evaluation/reports/metrics_B.json --baseline evaluation/reports/metrics_A.json
```

## Preuve de plomberie (28/11/2026, `--offline`)

`run_eval.py --offline` pour A et B puis `compare.py` sur les deux rapports : chaîne complète
fonctionnelle, `acl_leaks == 0` des deux côtés, graphique et tableaux générés, taxonomie d'erreurs
calculée (hors réseau les sourçables se répartissent en `retrieval_miss`/`over_abstention` car le
LLM `test:` s'abstient). Les métriques RAGAS apparaissent `n/a` sans juge — attendu. Tests : la
suite complète reste verte, 9 nouveaux tests pour la taxonomie.

## Décision finale

> _À compléter après l'exécution Ollama (puis Azure)._ Indiquer la configuration retenue, les
> chiffres clés (faithfulness, citation_accuracy, latence p95, fautes), les biais observés du juge,
> et la justification au regard des critères ci-dessus.
