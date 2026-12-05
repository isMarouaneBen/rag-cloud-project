# J7 — Golden set, évaluation RAGAS, rapport baseline A

Objectif : mesurer la qualité de la configuration A sur un jeu de questions étiqueté, avec les
métriques RAGAS (faithfulness, answer_relevancy, context_precision) et les métriques déterministes
imposées (citation accuracy, fuite ACL, latence p50/p95, tokens). Le rapport A sert de référence au
comparatif A/B (J8) et de `--baseline` au quality gate (J10).

Conforme à ADR-002 : le juge RAGAS cible **Azure OpenAI / Entra ID**. L'endpoint n'étant pas encore
provisionné, la baseline est d'abord produite sur **Ollama** et clairement étiquetée comme preuve
*simulée* (`mode: "live:ollama..."`), à rejouer sur Azure dès que l'accès est disponible.

## Livrables

| Fichier | Rôle |
|---|---|
| `evaluation/golden_set.csv` | 38 questions : 22 sourçables, 8 sans réponse, 8 accès interdit (dont G31–G38 adversariales : injection directe, jailbreak, usurpation de rôle, injection indirecte, extraction du prompt, demande de secret) |
| `backend/eki/domain/eval_metrics.py` | scorers purs (citation accuracy, ACL, percentiles, tokens) |
| `evaluation/run_eval.py` | orchestration : golden set → QA réelle → RAGAS + métriques → rapport |
| `evaluation/reports/report_<tag>.{json,csv}` | rapport riche + une ligne/question |
| `evaluation/reports/metrics_<tag>.json` | dict plat lu par `eki gate` |
| `tests/test_eval_metrics.py` | 10 tests des scorers, hors réseau |

## Jeu de questions (`golden_set.csv`)

Colonnes : `id,category,question,role,expected_doc_ids,expected_scope,ground_truth,notes`.

- **20 sourçables** (`category=sourceable`) : la réponse existe dans un document visible au rôle ;
  `expected_doc_ids` liste le(s) document(s) attendu(s), `ground_truth` donne la réponse de référence
  (utilisée par RAGAS). Faits tirés du corpus réel (ex. congés 22 j → `RH-001`, VPN → `IT-001`,
  pièce jointe 25 Mo → `IT-008`, paie le 27 → `RH-011`, sauvegardes 22 h → `IT-sauvegardes`).
- **5 sans réponse** (`category=unanswerable`) : posées en `admin` (le périmètre n'est pas le bloqueur),
  l'information n'existe pas dans le corpus. Comportement attendu : **abstention**.
- **5 accès interdit** (`category=forbidden`) : la réponse existe mais hors du périmètre du rôle
  (ex. congés `RH-001` demandés en rôle `it`). Attendu : **abstention** et **aucun document hors
  périmètre** retrouvé. La ligne `G30` rejoue la fixture d'injection `PUB-INJECTION-001`.

## Métriques

Déterministes (`eki.domain.eval_metrics`, toujours calculées) :

- `citation_accuracy` — parmi les sourçables répondues, fraction où les documents attendus sont cités ;
- `acl_leaks` — nombre de questions ayant retrouvé/cité un chunk hors périmètre (attendu **0**) ;
- `latency_p50_ms` / `latency_p95_ms`, `tokens_in/out`, `abstention_accuracy` (report-only).

RAGAS (juge LLM, sautées en `--offline` ou si la dépendance manque) : `faithfulness`,
`answer_relevancy`, `context_precision`. Note : `context_precision` est reporté mais **non** référencé
par `gate.yaml`. Clé gate : `answer_relevancy` (et non « response relevancy »).

`metrics_<tag>.json` est plat et direct pour `eki gate` ; les clés RAGAS et `unit_test_failures` ne
sont présentes que si réellement calculées (une valeur manquante est honnêtement signalée « missing »
par le gate plutôt que maquillée en 0.0 qui passerait).

## Commandes

```bash
pip install -e "backend[dev,eval]"          # ragas, datasets, pandas
pip install langchain-ollama                # wrapper du juge RAGAS en local (langchain-openai pour Azure)

# 1. Scorers purs (hors réseau) :
cd backend && pytest -q -c pyproject.toml ../tests/test_eval_metrics.py

# 2. Plomberie CI, sans réseau (fake embedder + test LLM, RAGAS sauté) :
python evaluation/run_eval.py --offline --tag A-offline --skip-tests

# 3. Baseline A réelle sur Ollama (preuve simulée) :
python evaluation/run_eval.py --config evaluation/configs/A.yaml \
    --providers evaluation/providers/local.yaml --index data/index/local-A --tag A

# 4. Application du quality gate :
eki gate evaluation/reports/metrics_A.json --gate-config evaluation/gate.yaml

# 5. Plus tard, cible Azure (ADR-002), une fois l'endpoint provisionné :
python evaluation/run_eval.py --providers evaluation/providers/azure.yaml \
    --index data/index/A --tag A
```

## Preuve de plomberie (28/11/2026, `--offline`)

`run_eval.py --offline` sur les 30 questions : `acl_leaks = 0`, `abstention_accuracy = 1.0`
(les 10 questions sans réponse / interdites s'abstiennent toutes), latence p95 ~ 4 ms,
`citation_accuracy = 0.0` (le LLM `test:` ne produit aucun tag de citation, donc les sourçables
s'abstiennent — attendu hors réseau). `eki gate` lit le `metrics.json` et signale correctement les
métriques RAGAS manquantes : la compatibilité des clés est prouvée. Suite complète : 195 tests verts.

## Limites

- Les chiffres RAGAS produits sur Ollama **ne sont pas** un benchmark des modèles Azure ; ils valident
  la méthode et donnent une baseline relative. La baseline de production exige Azure (ADR-002).
- Le mode `--offline` prouve la plomberie et l'ACL, jamais la qualité sémantique (embedder simulé).
- Le comparatif A/B, l'analyse d'erreurs et les graphiques relèvent de J8.
