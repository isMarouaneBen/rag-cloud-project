# Runbook d'exploitation — Enterprise Knowledge Intelligence

Public : l'opérateur de la démonstration (VM + Azure). Mis à jour le 5 décembre 2026.
Architecture : `README.md` ; déploiement : `infra/README.md` ; réseau : `docs/ADR-006-posture-reseau.md` ;
menaces : `docs/THREAT-MODEL.md`.

## 1. Repères

| Élément | Où |
|---|---|
| Démonstration publique | `https://<eki_vm_host>` (`infra/ansible/inventory/group_vars/all.yml`) |
| Conteneurs sur la VM | `eki-backend-auth` (API, 127.0.0.1:8001) et `eki-frontend-proxy` (nginx, 80/443) |
| Configuration de l'API | `/opt/eki/eki.env` (non secret) et `/etc/eki/auth.env` (secrets, 0600, root) |
| Ce qui est servi | `GET /api/release` (authentifié) : config, snapshot et son SHA-256, modèles, empreinte des prompts, `release.json` |
| Journaux | `docker logs eki-backend-auth` (JSON, une ligne par requête + un évènement `answer` par réponse) ; Application Insights `appi-eki` |
| Alertes | 3 règles `alert-eki-*` → groupe d'action `ag-eki-ops` (courriel) ; budget `budget-eki` |
| Images | ACR `eki-backend:<sha>`, déployées **par digest** ; manifeste `release-manifest-<sha>` dans les artefacts de la release GitHub |

Les journaux ne contiennent jamais le texte des questions ni des réponses (tests
`test_api_observability.py`, `test_telemetry.py`) : seulement rôle, durées, jetons, coût,
abstention, nombre de citations, dégradations et versions.

## 2. Objectifs de service (SLO)

Fenêtre : 28 jours glissants. Ce sont des objectifs de démonstration, à revoir avec un usage réel.

| SLO | Objectif | Mesure | Alerte |
|---|---|---|---|
| Disponibilité | ≥ 99 % des `POST /api/query` sans réponse 5xx (budget d'erreur : 1 %) | table `requests` | > 5 réponses 5xx en 15 min (`alert-eki-server-errors`, sév. 1) |
| Latence | p95 de `POST /api/query` ≤ 15 s ; p50 ≤ 5 s | `requests.duration` | p95 > 15 s sur 15 min, au moins 5 requêtes (`alert-eki-query-latency-p95`, sév. 2) |
| Utilité | ≤ 60 % d'abstentions par heure (au moins 10 réponses) | évènements `answer` | `alert-eki-abstention-rate` (sév. 2) |
| Qualité livrée | faithfulness ≥ 0,70, answer_relevancy ≥ 0,60, citation_accuracy ≥ 0,90, answer_rate ≥ 0,80, ≥ 10 échantillons RAGAS | porte `evaluation/gate.yaml` à chaque release | release bloquée |
| Sécurité | 0 fuite ACL | `gate-offline.yaml` (chaque push) et `gate.yaml` (release) | CI / release bloquées |
| Coût | ≤ 100 USD/mois sur `rg-eki` | budget Azure, `cost_usd` des évènements `answer` | courriels à 25/50/75/90/100 % |

Une panne totale de la VM ne produit aucune requête, donc aucune alerte 5xx. La sonde externe
`.github/workflows/availability.yml` couvre ce cas sans crédit Azure : toutes les heures, elle
vérifie `GET /health/ready` (3 essais à 30 s) et la validité du certificat TLS (≥ 14 jours). Un échec
envoie un courriel GitHub à la dernière personne qui a modifié la planification. L'adresse vient de
la variable de dépôt `EKI_PUBLIC_URL` (par défaut la VM de laboratoire). Limites : détection en une
heure au pire, sans historique de disponibilité ; GitHub suspend les planifications d'un dépôt
public inactif depuis 60 jours.

## 3. Requêtes utiles (Application Insights → Journaux)

```kusto
// Réponses et taux d'abstention par heure
traces
| where message == "answer"
| extend abstained = tostring(customDimensions.abstained) =~ "true"
| summarize answers = count(), abstention_rate = avg(iff(abstained, 1.0, 0.0)) by bin(timestamp, 1h)

// Coût et jetons par jour (prix du profil fournisseur, evaluation/providers/azure.yaml)
traces
| where message == "answer"
| summarize cost_usd = sum(todouble(customDimensions.cost_usd)),
            tokens = sum(toint(customDimensions.tokens_in) + toint(customDimensions.tokens_out))
  by bin(timestamp, 1d)

// Où passe le temps : p95 par étape
traces
| where message == "answer"
| summarize rewrite = percentile(toint(customDimensions.rewrite_ms), 95),
            retrieval = percentile(toint(customDimensions.retrieval_ms), 95),
            rerank = percentile(toint(customDimensions.rerank_ms), 95),
            generation = percentile(toint(customDimensions.generation_ms), 95)
  by bin(timestamp, 1h)

// Dégradations (rewrite_failed, rerank_failed, generation_failed...)
traces
| where message == "answer" and tostring(customDimensions.fallbacks) != ""
| summarize count() by fallbacks = tostring(customDimensions.fallbacks)

// Version réellement servie (après un déploiement)
traces
| where message == "answer"
| summarize last_seen = max(timestamp) by experiment = tostring(customDimensions.experiment),
    index = tostring(customDimensions.index_version), prompts = tostring(customDimensions.prompt_version),
    model = tostring(customDimensions.served_model)

// Erreurs serveur avec leur trace_id (à rapprocher des journaux du conteneur)
union requests, traces, exceptions
| where (itemType == "request" and toint(resultCode) >= 500) or severityLevel >= 3
| project timestamp, itemType, name, resultCode, message, type,
          trace_id = tostring(customDimensions.trace_id)

// Qualité mesurée à chaque release (évènements eval_run, `eki publish-eval`)
traces
| where message == "eval_run"
| extend d = customDimensions
| project evaluated = todatetime(d.checked_at_utc), experiment = tostring(d.experiment),
          commit = substring(tostring(d.git_sha), 0, 12), source = tostring(d.source),
          faithfulness = todouble(d.faithfulness), answer_relevancy = todouble(d.answer_relevancy),
          answer_rate = todouble(d.answer_rate), acl_leaks = toint(d.acl_leaks),
          p95_s = todouble(d.latency_p95_ms) / 1000, cost_usd = todouble(d.cost_usd),
          gate_passed = tostring(d.gate_passed) =~ "true", violations = tostring(d.gate_violations)
| order by evaluated desc

// Même source en courbes, une valeur par évaluation
traces
| where message == "eval_run"
| extend d = customDimensions
| project evaluated = todatetime(d.checked_at_utc), faithfulness = todouble(d.faithfulness),
          answer_relevancy = todouble(d.answer_relevancy), answer_rate = todouble(d.answer_rate)
| render timechart
```

Chaque release évaluée envoie un évènement `eval_run`, porte verte ou rouge : configuration, commit,
snapshot, modèles, empreinte des prompts, métriques agrégées et verdict de la porte. Aucune ligne
par question n'en fait partie (pas de texte de question). L'heure de référence est
`checked_at_utc`, l'heure de l'évaluation, et non celle de l'envoi. Prérequis : la variable
`APPLICATIONINSIGHTS_CONNECTION_STRING` de l'environnement GitHub `azure` ; sans elle, l'étape ne
publie rien. Pour charger un rapport antérieur depuis un poste opérateur (`az login`, rôle
`Monitoring Metrics Publisher` attribué par Terraform) :

```bash
export APPLICATIONINSIGHTS_CONNECTION_STRING="$(terraform -chdir=infra/terraform output -raw app_insights_connection_string)"
eki publish-eval evaluation/reports/report_live-A-38.json --source backfill
eki publish-eval evaluation/reports/report_live-B-38.json --source backfill
```

Le `trace_id` est aussi renvoyé à l'utilisateur (en-tête `X-Trace-Id`, champ `trace_id`) : c'est
la clé pour retrouver une requête signalée.

## 4. Réagir à une alerte

### Réponses 5xx (`alert-eki-server-errors`)
1. `GET /health/ready` : 503 = snapshot vide ou runtime non chargé ; pas de réponse = conteneur arrêté.
2. Sur la VM : `docker ps -a`, puis `docker logs --tail 200 eki-backend-auth` ; chercher
   `"level": "ERROR"` et le `trace_id` (le détail de l'exception n'est que dans ce journal).
3. Une erreur Azure OpenAI (401/403) : vérifier que `id-eki-api` est attachée à la VM et garde
   « Cognitive Services OpenAI User » ; un 429 : quota TPM du déploiement `chat` (50k).
4. Si la dernière version est en cause : revenir à la précédente (section 5.2).

### Latence p95 (`alert-eki-query-latency-p95`)
1. Requête « Où passe le temps » : `generation` élevé = Azure OpenAI lent ou saturé (voir les
   métriques du compte `aoai-eki-*`) ; `rewrite`/`rerank` proches de leur délai (4 s / 8 s) =
   dégradations à venir.
2. La VM (B1s) est petite : `docker stats` ; une charge CPU continue sur FAISS/BM25 indique un
   index trop gros pour cette taille.
3. Les délais par étape font abstenir plutôt qu'attendre : une hausse de latence s'accompagne
   souvent d'une hausse d'abstention.

### Taux d'abstention (`alert-eki-abstention-rate`)
1. Requête « Dégradations » : `generation_failed` = appels au modèle en échec (5xx/429 Azure) ;
   `rewrite_failed`/`rerank_failed` = étapes LLM en échec, le pipeline continue en mode dégradé.
2. Sans dégradation : le contenu ne couvre pas les questions posées, ou le seuil `min_score` /
   le prompt `strict` refusent trop. Rejouer le golden set (`python evaluation/run_eval.py
   --providers evaluation/providers/azure.yaml --index data/index/A --tag diag`) et comparer
   `answer_rate` à la baseline.
3. Vérifier que la version servie est celle attendue (requête « Version réellement servie »).

### Budget (courriel Azure Cost Management)
1. Requête « Coût par jour » pour la part LLM ; Cost Management pour le reste (VM, stockage, logs).
2. Arrêter la VM hors démonstration (`az vm deallocate`) ; baisser `per_category` n'est pas une
   option pour la release (la porte exige ≥ 10 échantillons RAGAS).

## 5. Opérations courantes

### 5.1 Livrer une version
1. GitHub → Actions → *Release* (`index_version`, `config`). La release évalue, applique la porte,
   écrit `release.json`, scanne l'image puis la pousse ; le résumé affiche la commande de déploiement
   **avec le digest**.
2. `cd infra/ansible && ansible-playbook playbooks/40-deploy-backend.yml -e eki_vm_host=<vm> -e eki_backend_image=<acr>/eki-backend@sha256:<digest>`.
   La config servie est lue dans `release.json` ; l'API refuse de démarrer si config, snapshot,
   modèle ou prompts diffèrent, et le script d'activation remet alors l'ancienne version.
3. Contrôle : `GET /api/release` (connecté) doit montrer le `git_sha` et le `snapshot_sha256`
   du manifeste de la release.

### 5.2 Revenir à la version précédente
Pendant l'activation, l'ancienne version est restaurée automatiquement en cas d'échec (`/health/ready`
local puis public). Après une activation réussie, l'ancien conteneur est supprimé : relancer le
déploiement (5.1, étape 2) avec le **digest de la release précédente** (artefact
`release-manifest-<sha>` de la release précédente, champ `image`).

### 5.3 Mettre à jour la base documentaire
`eki ingest --config evaluation/configs/A.yaml --out data/index/A --storage azure` publie un
nouveau snapshot `vYYYYMMDD-HHMMSS` (manifeste avec sommes SHA-256, envoyé en dernier), puis
release (5.1). `eki pull-index` refuse un snapshot dont un fichier ne correspond pas à sa somme.

### 5.4 Secrets
- Mot de passe de démonstration IT : `-e eki_rotate_it_password=true` au déploiement.
- Clé JWT : remplacer `EKI_JWT_SECRET` dans `/etc/eki/auth.env` (≥ 32 caractères :
  `python3 -c "import secrets; print(secrets.token_hex(32))"`), puis `docker restart eki-backend-auth`.
  Tous les jetons en cours deviennent invalides (pas de révocation individuelle).
- Aucun secret dans Terraform, Git ni l'image ; le dépôt est scanné par gitleaks à chaque push.

### 5.5 Certificat TLS
Renouvelé par `certbot.timer` ; le hook recharge nginx. Contrôle : `sudo certbot certificates`.

## 6. Diagnostic des refus au démarrage

| Message (journal du conteneur) | Cause | Action |
|---|---|---|
| `Not the gated release: config is 'X', the release gated 'Y'` | `EKI_CONFIG` différent de la config validée | redéployer sans `-e eki_config`, ou relancer la release avec la config voulue |
| `Not the gated release: snapshot_sha256 ...` | snapshot de l'image modifié après la release | reconstruire par la release, jamais à la main |
| `index integrity error: checksum mismatch for [...]` | fichier d'index altéré ou incomplet | republier le snapshot (5.3) |
| `Embedding model differs from the snapshot` | profil fournisseur ≠ modèle d'embeddings de l'index | réindexer avec le bon profil |
| `EKI_JWT_SECRET is required` | `/etc/eki/auth.env` absent ou vide | relancer le playbook (il génère les secrets au premier déploiement) |
