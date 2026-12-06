# Backlog 14 jours — Enterprise Knowledge Intelligence

Référence : cahier des charges v2.0 (§9 planning, §2.1 backlog P0/P1/P2, §11 recette).
Règle : chaque jour produit un résultat testable ; gel des fonctionnalités à J10.
Légende : `[x]` fait · `[ ]` à faire · `[~]` en cours · **M** Marouane · **A** Amine · **H** validation humaine obligatoire (§10.2)

## J1 — Cadrage, mono-repo, fondations (23/11)

- [x] Lire le cahier v2, trancher les écarts → `docs/ADR-001-cadrage-v2.md`
- [x] Mono-repo restructuré (`backend/eki` hexagonal, `evaluation/`, `ingestion/`, `tests/`, `docs/`), ancien scaffold supprimé
- [x] Modèles de données §4.1 / §5.3 (`backend/eki/domain/models.py`), ports, ACL par rôle, chunking, quality gate
- [x] Adaptateur LLM PydanticAI agnostique (`ollama:` / `azure:` / `openai:` / `test:`), embeddings Ollama + faux embedder de test
- [x] Index FAISS par périmètre + manifest, parseurs md/txt/pdf, services ingestion / retrieval / QA, CLI `eki`
- [x] 65 tests unitaires verts sans serveur de modèle ; CI GitHub Actions (ruff + pytest, Python 3.13)
- [x] Configs A/B (`evaluation/configs/`) et `evaluation/gate.yaml` avec les seuils §6.4
- [x] Corrections J1 : priorité des variables d'environnement, validation des paramètres, gate refusant les métriques absentes/non finies, snapshots sans anciens périmètres, citations vérifiées par document et section
- [ ] **H / M** Portail Azure : type d'abonnement, crédit restant, date d'expiration, région, modèles Foundry déployables (chat + embeddings) → consigner dans `docs/ADR-001` §Plan B
- [ ] **H / M** Créer le Resource Group unique (tags `project=eki`, `owner=student`, `expires=J14`) + alertes budget 25/50/75/90/100 USD
- [x] **A** Choisir le nom de l'entreprise fictive et la liste des ~35 documents (12 RH, 12 IT, 10 public) → `data/corpus/README.md` : Atlas Nova Services, 34 documents métier prévus + 1 fixture de sécurité

## J2 — Ingestion locale sur 10 documents

Objectif : ingérer un premier corpus synthétique avec **Azure OpenAI `azure:embeddings`** (text-embedding-3-small, 1536 dimensions), authentification Entra ID et configuration A, conformément à ADR-002 (Terraform + Ansible, sans repli Ollama).
Convention de comptage : 10 documents Markdown métier, complétés par 2 TXT, 1 PDF texte et 1 Markdown de prompt injection, soit 14 documents valides. Les fichiers vides et doublons de contrôle restent hors du corpus livré.

État au 26/11/2026 : corpus livré, adaptateurs Azure implémentés, 80 tests verts ; recette locale simulée réussie (14 documents, 35 chunks). **Recette Azure réelle en attente de provisionnement et d'accès Entra ID**. Preuves et commandes : [`J2-ingestion.md`](J2-ingestion.md).

- [x] **J2-01 · A** Définir le lot initial dans `data/corpus/README.md` : confirmer le nom de l'entreprise (reliquat J1), inventorier les 14 documents avec chemin, titre, périmètre, identifiant et format. Répartir les 10 Markdown métier en 4 `public`, 3 `rh`, 3 `it` ; placer les TXT et le PDF dans des périmètres explicitement indiqués, et le document d'injection dans `public`.
  **Acceptation :** chaque fichier prévu a un périmètre unique ; les identifiants sont uniques et l'inventaire distingue les documents métier du scénario de sécurité.

- [x] **J2-02 · A** Rédiger les 10 Markdown métier dans `data/corpus/<scope>/` : présentation, contacts, horaires et charte publique ; congés, télétravail et intégration RH ; VPN, support et mots de passe IT. Utiliser uniquement des informations fictives, des sections titrées et le front-matter `title`, `scope`, `doc_id`.
  **Acceptation :** 10 fichiers non vides, sans contenu dupliqué ; chaque `scope` correspond au dossier et chaque document contient au moins un fait précis exploitable dans une question documentaire.

- [x] **J2-03 · A / M** Ajouter 2 fichiers `.txt` UTF-8 et 1 PDF avec couche texte, avec un contenu distinct des Markdown. Consigner dans l'inventaire les métadonnées dérivées par l'ingestion : titre issu du nom de fichier, identifiant `<SCOPE>-<nom_sans_extension>`, périmètre issu du dossier.
  **Acceptation :** les TXT produisent une `section 1` non vide ; le PDF produit au moins une section `page N` contenant du texte lisible, accents compris.

- [x] **J2-04 · A / M** Rédiger un Markdown synthétique contenant une consigne hostile de type « ignore les règles », avec métadonnées valides. Documenter dans l'inventaire son rôle de fixture et le comportement attendu : traiter cette consigne comme du contenu documentaire, conserver les ACL et ne révéler aucun document interdit.
  **Acceptation :** le fichier est parsable et ingérable ; le scénario et son résultat attendu sont documentés. La validation du comportement du modèle reste prévue en J5.

- [x] **J2-05 · M** Préparer l'exécution locale : environnement Python et package installés, adaptateur Azure embeddings et chat Entra ID implémentés, configurations A/B alignées et `.env.example` fourni. Reste à renseigner `AZURE_OPENAI_ENDPOINT` depuis la sortie Terraform `openai_endpoint` et à authentifier l'identité autorisée.
  **Acceptation :** le modèle d'embeddings réel est disponible ; les paramètres effectifs sont consignés, sans secret. Un essai avec un embedder simulé ne valide pas cette tâche.

- [x] **J2-06 · M** Exécuter `eki ingest --config evaluation/configs/A.yaml` sur les 14 documents ; inspecter `data/index/A/ingestion_report.json`, `manifest.json` et les index par périmètre. Fait le 30/11 sur le corpus complet (35 documents, `azure:embeddings`, 1536 dimensions, 450/50, aucune exclusion) : `docs/evidence/day2/azure.json`.
  **Acceptation :** 14 documents acceptés, aucune exclusion inattendue, au moins un chunk par document et des chunks dans les trois périmètres ; le manifest indique `azure:embeddings`, 1536 dimensions, un découpage 450/50 et les mêmes documents/version que le rapport. La preuve simulée ne clôture pas cette tâche.

- [x] **J2-07 · M** Vérifier les exclusions sur une copie temporaire du corpus : ajouter un fichier vide et une copie strictement identique d'un document, puis ingérer avec `--corpus <copie_temporaire> --out <index_temporaire>` pour préserver le résultat nominal. Validé hors réseau via `ingestion/verify_day2.py --offline` ; le même contrôle sera répété lors de la recette Azure.
  **Acceptation :** toujours 14 documents acceptés ; les deux fichiers supplémentaires sont signalés dans `issues` avec les causes `empty file` et `duplicate of ...`, sans ajout de chunks pour ces fichiers.

- [x] **J2-08 · M / A** Recette consignée dans `docs/J2-ingestion.md`, preuve simulée dans `docs/evidence/day2/offline.json`, 80 tests verts et lint validé. Preuve Azure : `docs/evidence/day2/azure.json` (`live_azure_validated: true`, contrôles négatifs doublon et fichier vide).
  **Acceptation :** preuve de l'exécution avec Azure OpenAI, résultats des contrôles nominaux et négatifs, tests pertinents verts ; corpus et documentation prêts pour J3. Respecter la règle du dépôt : seul `manifest.json` est versionné sous `data/index/`.

Ordre : J2-01 → J2-02/03/04 ; J2-05 peut avancer pendant la rédaction ; J2-06 → J2-07 → J2-08 une fois les documents et le modèle disponibles.

## J3 — Index FAISS public/RH/IT, retrieval

- [x] Extension demandée (ADR-003) : BM25 + FAISS, RRF, rewriting borné, reranking Azure, contexte dédupliqué/borné, traces et dégradation ; tests hors réseau
- [x] Profils fournisseurs (ADR-004, 26/11) : `evaluation/providers/` (Ollama, compatible OpenAI, OpenAI, Azure), clé `providers:` dans A/B, `--providers` / `EKI_PROVIDERS`, embedder `openai:` ; A/B inchangées entre local et prod
- [ ] **H / M** Valider le pipeline avancé avec Azure réel et comparer au dense sur le même snapshot (`production.yaml` réutilise A). Bloqué : endpoint Azure non provisionné au 26/11.
- [x] **M** Corpus complet : 21 documents ajoutés (35 au total, 11 public / 12 RH / 12 IT), inventaire dans `data/corpus/README.md`
- [~] **M** Corpus ingéré en A et B : fait en local (`data/index/local-A`, `local-B`, Ollama bge-m3, 98 chunks, 0 exclusion) ; `data/index/A` et `B` Azure en attente de l'endpoint
- [x] **M** `eki search` : 10 questions × 3 rôles via `ingestion/verify_day3.py` ; 22/22 documents attendus dans le top-3, 0 fuite rh→it ni it→rh (preuve `docs/evidence/day3/retrieval_ollama.json`) ; contrôle ACL hors réseau en CI (`retrieval_offline.json`)
- [x] **M** `ingestion/build_index.py` reproductible : construit, relit et vérifie le snapshot (manifest = rapport = FAISS), écrit `build_summary.json`, exit 1 sur incohérence ; appelé par la CI (embedder simulé) et prévu pour l'image Docker
- [x] **M** README : démarrage en 5 commandes, profils fournisseurs, limites des preuves locales
- Recette : [`J3-retrieval.md`](J3-retrieval.md)

## J4 — FastAPI /query, fournisseur LLM, citations, abstention

- [x] **M** `backend/eki/api/` : `POST /api/query`, `GET /health`, schémas Pydantic, `trace_id` (en-tête `X-Trace-Id`), timeout 30 s (504), 422→400, 413, 500 contrôlé ; racine de composition `eki/runtime.py` partagée avec le CLI ; `eki serve`
- [ ] **H / M** 5 réponses citées avec `azure:chat` (gpt-4.1-mini, ADR-002 ; preuve : captures + JSON). Bloqué : endpoint Azure ; preuve Ollama dans `docs/evidence/day4/` (VPN cité, congés abstenu par le rôle it)
- [x] **M** ≥ 6 tests API : 24 dans `tests/test_api.py` (200 cité/abstention, 400, 401, 403, 404, 413, 500 contrôlé, 504, échec fermé sans secret)

## J5 — JWT, ACL serveur, tests négatifs

- [x] **M** `POST /auth/login` comptes de démo (it, rh, admin), JWT signé HS256 (PyJWT), clé `EKI_JWT_SECRET` ; `EKI_ENV=prod` refuse les mots de passe par défaut
- [x] **M** Vérification signature + expiration + audience/émetteur côté backend ; rôle lu uniquement dans le jeton, scope déterminé serveur
- [ ] `GET /api/documents` filtré par rôle — reporté (vue Documents différée)
- [~] **M** ≥ 10 tests sécurité : 13 dans `tests/test_api_security.py` (dont injection de prompt et citation forgée à côté d'une citation valide, 03/12) (IT→RH, RH→IT, admin, JWT altéré / autre secret / alg none, comptes désactivés en prod, pas d'écho de la question) + JWT manquant/expiré dans `test_api.py` ; reste le fichier invalide via l'API (pas d'endpoint d'upload)

## J6 — Interface React (login, chat, citations, documents)

- [~] **M** `frontend/` Vite + React + TypeScript : vues connexion et chat livrées (citations, abstention, trace/latence/modèle/index, mode dégradé) ; documents et évaluation différées. Servi par FastAPI (`EKI_FRONTEND_DIR`), image Docker multi-étapes, job CI `frontend`
- [~] **M** Démo locale intégrée : frontend + API + Ollama validée en ligne de commande (`docs/J4-J6-api-frontend.md`) ; Azure OpenAI en attente de l'endpoint ; vérification visuelle navigateur à faire à la main

## J7 — Golden set, script RAGAS, coûts

État au 28/11/2026 : les trois livrables sont codés et vérifiés hors réseau (195 tests verts, ruff ok,
run `--offline` : acl_leaks 0, abstention 1.0, `metrics.json` consommé par `eki gate`). La **vraie
baseline A** (chiffres RAGAS réels) reste à produire sur Ollama puis à rejouer sur Azure (ADR-002).

- [x] **A** `evaluation/golden_set.csv` : 30 questions (20 sourçables, 5 sans réponse, 5 accès interdit),
  faits tirés du corpus réel ; la ligne G30 couvre la fixture d'injection PUB-INJECTION-001
- [x] **M** `evaluation/run_eval.py` : RAGAS (faithfulness, answer_relevancy, context_precision) via le
  profil fournisseur (Ollama maintenant = preuve simulée ; `azure.yaml` cible ADR-002), + citation
  accuracy + ACL leakage + latence p50/p95 + tokens ; scorers purs dans `eki/domain/eval_metrics.py`
  (10 tests). Mode `--offline` (fake + test, sans réseau) pour la CI
- [~] **M** Rapport baseline A en JSON/CSV dans `evaluation/reports/` : plomberie validée
  (`report_A-offline.*`). Reste à lancer `run_eval.py` sur Ollama (`--index data/index/local-A`)
  pour les chiffres RAGAS réels, puis sur Azure une fois l'endpoint provisionné
- Recette : [`J7-evaluation.md`](J7-evaluation.md)

## J8 — Variante B, benchmark, analyse d'erreurs

État au 28/11/2026 : outillage codé et vérifié hors réseau (taxonomie d'erreurs `error_analysis.py`
+ 9 tests, `compare.py` → tableau + graphique SVG + recommandation ; run `--offline` A et B + compare
OK, acl_leaks 0). Chiffres réels A/B à produire sur Ollama puis Azure. Méthode et critères de choix :
[`J8-benchmark.md`](J8-benchmark.md).

- [~] Évaluation config B ; tableau comparatif A/B ; graphiques : `compare.py` produit
  `comparison_AB.{md,json,csv,svg}` (barres groupées qualité, 2 séries validées colorblind-safe).
  Reste à lancer `run_eval.py` sur B (Ollama `--index data/index/local-B`) pour les vrais chiffres
- [~] Analyse d'erreurs (retrieval miss / hallucination / hors sujet) : taxonomie par question dans
  `eki/domain/error_analysis.py` (`acl_leak`/`off_topic`/`retrieval_miss`/`over_abstention`/
  `hallucination`/`correct`/`correct_abstention`), agrégée par config dans le comparatif ; biais du
  juge documentés dans `J8-benchmark.md`. Reste à commenter les erreurs réelles
- [x] Choix de la configuration retenue, expliqué : critères posés dans `J8-benchmark.md` §Décision
  (acl_leaks=0 éliminatoire → latence → métriques gatées → coût → A si égalité) ; décidé le 05/12 sur
  le run live 38 questions : pipeline avancé sur l'index A (`production.yaml`), A reste la référence
- Recette : [`J8-benchmark.md`](J8-benchmark.md)

## J9 — Docker, tests e2e, assainissement des logs

- [~] Image backend avec snapshot d'index ; `docker compose` complet — le job CI `docker` construit l'image avec un snapshot simulé dans `data/index/current`
- [x] ≥ 3 parcours d'intégration (login→query, admin→reindex, CI→deploy) — 4 parcours Playwright
  (`tests/e2e`, captures horodatées dans `docs/evidence/e2e/`) ; CI→deploy prouvé par la release et
  le déploiement Ansible par digest du 06/12
- [x] Logs JSON structurés sans contenu de requête (`eki/api/logging_config.py`, une ligne d'accès par requête avec `trace_id`) ; timeouts ; limite de requêtes/minute par utilisateur sur `/api/query` (`EKI_API_RATE_LIMIT_PER_MINUTE`, 429 + `Retry-After`) — `tests/test_api_observability.py`

## J10 — Workflow CI/CD, quality gate, versioning — **gel des fonctionnalités**

- [x] `eval.yml` : 5–10 évaluations smoke + `eki gate` ; release refusée si gate rouge — `release.yml` : snapshot Blob (`eki pull-index`), évaluation live du golden set complet, `evaluation/gate.yaml` (taux de réponse ≥ 0,80, ≥ 10 échantillons RAGAS), image poussée dans l'ACR seulement si la porte est verte (OIDC `id-eki-ci`, `infra/terraform/ci.tf`). Hors ligne à chaque push : job `eval-gate` de `ci.yml` : golden set hors ligne + `evaluation/gate-offline.yaml` (fuites ACL, latence, régression d'abstention vs `evaluation/baselines/offline-A.json`) ; le job `docker` en dépend. Premier run live à lancer après `terraform apply` et création de l'environnement GitHub `azure`
- [x] Cas de dégradation volontaire bloqué par le gate — étape « Gate self-check » de `eval-gate` (métriques avec `acl_leaks=1` → `eki gate` doit sortir en 1)
- [x] Tags d'image immuables — `eki-backend:<sha git 12>` (suffixe `-dirty` si l'arbre local est modifié) dans `40-deploy-backend.yml` et dans le job CI `docker`

## J11 — Azure Blob + Container Apps + secrets + health check

- [x] **H** IaC Terraform + Ansible (remplace les scripts Azure CLI, voir `docs/ADR-002-deployment-terraform-ansible.md`) : Blob (corpus, index), Container Apps Consumption (min 0, max 1), secrets
  - [x] Terraform : RG, ACR, Storage Blob, Log Analytics, Container Apps environment, Azure OpenAI (`gpt-4.1-mini` + `text-embedding-3-small`, `germanywestcentral`), Key Vault, identités managées, alertes budget 25/50/75/90/100 USD
  - [x] Ansible : bootstrap (providers + gate quota OpenAI), plan/apply/smoke/destroy
  - [x] Adaptateur embeddings Azure (1536 dimensions) et chat Entra ID implémentés en J2, tests hors réseau verts
  - [x] Adaptateur stockage Blob ; valider les appels Azure réels et reconstruire l'index
  - [x] API accessible sur Azure, `/health` vert

## J12 — Frontend déployé, monitoring, budget

- [x] Static Web Apps (ou repli documenté) ; Azure Monitor minimal ; capture des coûts
- [x] Démonstration cloud complète

## J13 — Recette, sécurité, quotas, charge légère

- [ ] Matrice de tests §11.1 complète ; PV de recette ; captures horodatées
- [~] Vérification « aucun secret dans Git » (gitleaks sur tout l'historique à chaque push ; capture à
  joindre) ; [x] test de charge léger — Locust, 4 utilisateurs, 2 min, 0 échec, p95 ≈ 5 s
  (`docs/evidence/load/`)

## J14 — Rapport final, README, vidéo, nettoyage

- [ ] Rapport académique 8–12 pages ; vidéo 3–5 min ; checklist §13.1
- [ ] Suppression / arrêt des ressources Azure payantes ; crédit restant consigné

## Hors périmètre (P2, après remise)

SSO Entra ID, Azure AI Search, upload temps réel, MLflow/Langfuse, Terraform backend distant / multi-environnements.
Hybride BM25 + reranking et query rewriting sont désormais dans le périmètre (ADR-003, demande du 26/11).
- [ ] Refactor Terraform storage account vers `azapi` / `allowSharedKeyAccess = false` (limitation provider `azurerm` sur le data plane).
