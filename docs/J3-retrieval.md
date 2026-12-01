# J3 — Index FAISS par périmètre et recette de retrieval

Recette du **26 novembre 2026**, branche `feat/ingestion`. Objectif du jour : corpus complet,
construction d'index reproductible, retrieval vérifié question par question sans fuite entre
périmètres.

## Résultat et limites

Le corpus passe de 14 à **35 documents** (11 public, 12 RH, 12 IT), tous acceptés à l'ingestion
sans exclusion. L'index est construit par `ingestion/build_index.py`, qui relit le snapshot et
refuse toute incohérence entre manifest, rapport d'ingestion et fichiers FAISS. La recette de
retrieval (`ingestion/verify_day3.py`) rejoue 10 questions pour les rôles `it`, `rh` et `admin`.

| Contrôle | Résultat (Ollama `bge-m3`, index `local-A`) |
|---|---|
| Documents ingérés | 35, 0 exclusion |
| Chunks (A, 450/50) | public 28 · it 34 · rh 36 |
| Exécutions question × rôle | 30 |
| Fuites ACL (chunk hors périmètre du rôle) | **0** |
| Document attendu dans le top-3, lorsque visible pour le rôle | **22/22** |

**Ces mesures proviennent d'un embedder local, pas d'Azure.** L'endpoint Azure OpenAI n'était
toujours pas provisionné le 26/11 ; `data/index/A` et `data/index/B` (Azure, 1536 dimensions)
restent à construire avec les mêmes commandes et le profil `azure.yaml` par défaut. Le hit@3 d'un
modèle local ne préjuge pas du hit@3 Azure et n'alimente pas la baseline du quality gate.
La comparaison dense / hybride sur Azure (`production.yaml`) reste ouverte.

## Commandes

```bash
# Index A et B (Azure par défaut ; ajouter --providers evaluation/providers/local.yaml en local)
python ingestion/build_index.py --config evaluation/configs/A.yaml --out data/index/A
python ingestion/build_index.py --config evaluation/configs/B.yaml --out data/index/B
# Recette retrieval : 10 questions, 3 rôles, 0 fuite, hit@3 >= 0.8 sinon exit 1
python ingestion/verify_day3.py --index data/index/A --config evaluation/configs/A.yaml
# Hors réseau (CI) : embedder simulé, contrôle ACL seulement
python ingestion/verify_day3.py --offline
```

Chaque exécution écrit `docs/evidence/day3/retrieval_<fournisseur>.json` : la liste des chunks
retournés par question et par rôle, le document attendu, les fuites éventuelles et le hit@k.
`build_index.py` écrit `build_summary.json` à côté du snapshot, avec l'empreinte SHA-256 du
corpus, pour comparer deux constructions.

## Questions de recette

| Question | Document attendu | Périmètre |
|---|---|---|
| Comment me connecter au VPN ? | IT-001 | it |
| Quel est le crédit annuel de congés ? | RH-001 | rh |
| Quels sont les horaires d'ouverture du Campus Atlas ? | PUB-003 | public |
| Combien de jours de formation par an ? | RH-004 | rh |
| Quel est le plafond de remboursement d'un repas en mission ? | RH-005 | rh |
| Quand les postes reçoivent-ils les mises à jour de sécurité ? | IT-006 | it |
| À qui signaler un courriel frauduleux ? | IT-007 | it |
| Quelle est la taille maximale d'une pièce jointe ? | IT-008 | it |
| Quel est le délai de paiement des factures des partenaires ? | PUB-008 | public |
| Quel jour la paie est-elle virée ? | RH-011 | rh |

Pour une question RH posée par le rôle `it` (et inversement), le résultat attendu n'est pas
« aucun résultat » mais « aucun chunk hors périmètre » : la recherche renvoie des chunks publics
ou du périmètre propre, souvent peu pertinents, que le service QA écartera ensuite par le seuil
`min_score` ou par l'absence de citation valide. La fuite est contrôlée deux fois : le service de
retrieval ne cherche que dans les périmètres autorisés, puis refiltre défensivement les résultats.

## Reproductibilité et image Docker

`build_index.py` est l'unique point d'entrée de construction. Même corpus, même configuration,
même embedder et même `--version` donnent le même manifest (hors horodatage). Le `Dockerfile`
copie `data/index/current` : il suffit de construire avec `--out data/index/current` avant
`docker build`. Seul `manifest.json` est versionné sous `data/index/` (`.gitignore`).

La CI exécute la construction avec l'embedder simulé `fake:ci` puis la recette J3 hors réseau ;
elle garantit la cohérence du pipeline et l'absence de fuite ACL, pas la qualité sémantique.

## Suite (J4)

API FastAPI `POST /api/query` et `GET /health` câblées sur les mêmes services et profils,
réponses citées avec `azure:chat` dès que l'endpoint est disponible, puis tests API.
