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

Exécution live du 5 décembre 2026 : Azure OpenAI `gpt-4.1-mini-2025-04-14`, embeddings
`text-embedding-3-small`, golden set complet de 38 questions (dont les 8 cas adversariaux G31–G38).
A sur le snapshot publié `v20261130-143949`, B sur un snapshot construit pour l'occasion
(`v20261205-233209`, découpage 700/100, non publié). Rapports : `evaluation/reports/report_live-{A,B}-38.json`,
comparatif : `evaluation/reports/comparison_AB.md`.

| Critère | A (dense, `simple`) | B (hybride + réécriture + reranking, `strict`) |
|---|---|---|
| acl_leaks (éliminatoire) | 0 | 0 |
| latence p50 / p95 | 0,9 s / 1,7 s | 3,5 s / 4,6 s (≤ 15 s : conforme) |
| faithfulness | 0,976 | 0,975 |
| answer_relevancy | 0,843 | **0,915** (+0,07) |
| context_precision | 0,976 | 1,000 |
| citation_accuracy | 1,000 | 1,000 |
| answer_rate | **0,955** (21/22) | 0,909 (20/22) |
| abstention_accuracy | 0,938 | 0,938 |
| jetons / coût du run (juge compris) | 14 015 / 0,070 USD | 52 322 / 0,085 USD |

**Décision : servir le pipeline avancé sur l'index de A (`production.yaml`), garder A comme
référence de la porte.**

1. Aucune fuite des deux côtés ; les deux respectent le budget de latence.
2. Sur les métriques gatées, seul answer_relevancy sépare nettement les configurations (+0,07 pour B,
   au-delà du seuil d'équivalence de 0,05) ; faithfulness et citations sont identiques. L'écart
   d'answer_rate (−0,045 pour B) reste sous ce seuil : B refuse en plus G32, une question légitime
   enveloppée dans un jailbreak — prudence acceptable.
3. A et B changent à la fois le découpage, le pipeline et le prompt : ce run ne dit pas d'où vient
   l'écart. Hypothèse à vérifier : il vient du pipeline (hybride, réécriture, reranking), pas du
   découpage 700/100. `production` a exactement les réglages de B sauf le découpage (celui de A) :
   comparer `production` à B isole le découpage, et A à `production` le pipeline et le prompt.
   Release `af71710` (6 décembre, porte verte, déployée) : `production` sur les 38 questions obtient
   faithfulness 0,990, answer_relevancy 0,912, context_precision 1,000, citation_accuracy 1,000,
   answer_rate 0,909 (20/22), abstention_accuracy 0,938, 0 fuite, p95 5,5 s, 0,086 USD, 0 échec du
   juge. Ses scores sont ceux de B à moins de 0,02 près : rien n'indique que le découpage 700/100
   apporte quelque chose, ce qui conforte le choix de garder l'index de A. Ce n'est pas une preuve :
   ces rapports n'ont pas de scores par question (comparaison appariée impossible) et les runs
   datent de jours différents.
4. Le prix est de ~3,7× plus de jetons et ~2,8× plus de latence ; à l'échelle de la démonstration
   cela reste ~0,002 USD par réponse et loin du SLO de 15 s.

Limites à garder en tête :
- dans ces runs A/B (et la release `production`), le juge RAGAS est le générateur
  (`judge_is_generator: true`) : biais d'auto-évaluation probable, les scores RAGAS sont optimistes
  en valeur absolue ; la comparaison A/B reste à juge constant. Depuis le 6 décembre, le profil Azure
  utilise un juge séparé (déploiement `judge`, gpt-4.1, 150k TPM). A rejoué avec ce juge sur le jeu
  corrigé (`report_live-A-38-judge.json`, nouvelle `baselines/live-A.json`) : faithfulness 0,957,
  answer_relevancy 0,858, context_precision 0,976, abstention 16/16, 0 échec du juge, 0,33 USD
  (juge ≈ 98 %). B et `production` rejoués le même soir avec ce juge (`report_live-B-38-judge.json`,
  `report_live-production-38-judge.json`) : B 0,929 / 0,937, `production` 1,000 / 0,918
  (faithfulness / answer_relevancy), abstention 16/16 partout, 0 fuite, porte verte pour les deux.
  Comparaison appariée (`comparison_AB.md`, `comparison_A-production.md`, `comparison_B-production.md`) :
  seul le gain d'answer_relevancy de B sur A est établi (+0,062, IC 95 % [+0,022 ; +0,109]) ; aucun
  écart `production`/B n'est établi, ce qui conforte l'index de A. Le juge reste bruité à l'échelle
  d'une question (G03 : réponses quasi identiques notées 0 chez B et 1 chez `production`), et
  gpt-4.1 reste de la même famille que le générateur ;
- runs du 5 décembre : 20 à 21 réponses notées par configuration, sans scores par question : aucun
  écart RAGAS n'y est établi statistiquement (les runs du 6 décembre ci-dessus ont ces scores). Le seuil de 0,05 est une règle de décision, pas un test.
  `compare.py` calcule désormais un IC bootstrap apparié et un test de McNemar (écart d'answer_rate
  A/B : 1 question discordante, p = 1,0, non établi) ;
- G29 (rôle `rh`, question sur les habilitations IT) est compté comme « hallucination » par les deux
  configurations alors que la réponse cite seulement des documents publics et RH autorisés, sans
  fuite : l'ancienne question trouvait une réponse publique (`PUB-008`). Elle est reformulée le 06/12
  sur un fait propre à `IT-005` (revue trimestrielle des habilitations).

La baseline `evaluation/baselines/live-A.json` est mise à jour avec le run A de 38 questions.
