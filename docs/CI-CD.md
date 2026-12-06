# Pipeline CI/CD

Trois boucles de qualité séparent un commit de la VM de démonstration. Chacune a un coût et un
périmètre différents : la CI ne touche jamais Azure, la release consomme des modèles réels et ne
publie qu'une image gatée, le déploiement reste une décision humaine.

![Pipeline CI/CD EKI](architecture/08-ci-cd.png)

[Version HTML autonome](architecture/08-ci-cd.html) · [variante sombre](architecture/08-ci-cd-dark.png)

Les workflows sont dans `.github/workflows/` : `ci.yml`, `release.yml` et `availability.yml`.
`azure-auth-check.yml` est un test manuel de la fédération OIDC, sans effet sur le pipeline.

## Vue d'ensemble

| Boucle | Workflow | Déclencheur | Identifiants Azure | Ce qui bloque |
|---|---|---|---|---|
| 1. CI hors ligne | `ci.yml` | push sur `main`, pull request, lundi 06:00 | aucun | lint, tests, évaluation hors ligne, porte `gate-offline.yaml`, scanners, build Docker |
| 2. Release live | `release.yml` | manuel (`workflow_dispatch`), environnement `azure` | OIDC `id-eki-ci`, aucun secret stocké | évaluation RAGAS sur l'index publié, porte `gate.yaml`, scan de l'image avant push |
| 3. Déploiement | `40-deploy-backend.yml` (Ansible) | opérateur | session `az` de l'opérateur (jeton ACR éphémère) | lecture de `release.json`, vérification `/health/ready`, retour arrière automatique |

Les trois workflows ne partagent aucun état : la CI reconstruit un index simulé, la release part
d'un snapshot publié dans Blob, le déploiement part d'une image ACR identifiée par son digest.

## Boucle 1 — CI hors ligne (`ci.yml`)

Déclencheurs : push sur `main`, toute pull request, et un cron hebdomadaire le lundi à 06:00 pour
faire apparaître les nouveaux avis de sécurité sans nouveau commit. Les permissions sont réduites
à `contents: read` et une nouvelle exécution annule la précédente sur la même branche.

Les actions tierces sont épinglées par SHA de commit, les dépendances Python viennent des verrous
hachés (`backend/requirements-ci.lock`, `backend/requirements.lock`) et l'installation échoue sur
tout wheel non listé.

| Job | Rôle | Points bloquants |
|---|---|---|
| `lint-test` | lint et tests unitaires | `ruff check backend tests`, `pytest`, `ruff ingestion evaluation`, reconstruction d'index avec `fake:ci` puis `ingestion/verify_day3.py --offline` |
| `eval-integration` | intégration RAGAS | `tests/test_ragas_eval.py`, sans appel Azure |
| `frontend` | interface React | `npm ci`, `npm audit --omit=dev --audit-level=high`, `tsc --noEmit`, `npm run build` |
| `security` | chaîne d'approvisionnement | `pip-audit` sur les dépendances de production (aucune exception) et sur l'outillage (exceptions justifiées dans `.pip-audit-ignore.txt`), `gitleaks` sur tout l'historique, `checkov` sur Terraform avec les risques acceptés de `.checkov.yaml` |
| `terraform` | infrastructure | `terraform fmt -check -recursive`, `init -backend=false`, `validate` (Terraform 1.17.3) |
| `eval-gate` | qualité RAG hors ligne | `run_eval.py --offline --skip-tests --tag ci`, `eki gate` avec `evaluation/gate-offline.yaml` et la baseline `evaluation/baselines/offline-A.json`, puis auto-test : un rapport dégradé (`acl_leaks = 1`) doit être refusé |
| `docker` | image | dépend des six jobs précédents ; construit un snapshot simulé dans `data/index/current`, construit `eki-backend:<sha12>`, scanne l'image avec Grype et échoue sur toute vulnérabilité haute ou critique corrigeable |

`gate-offline.yaml` vérifie ce qui est déterministe sans modèle réel : zéro fuite ACL, latence
p95 sous 5 s et non-régression de l'abstention par rapport à `offline-A.json`. Les métriques RAGAS
et `citation_accuracy` n'ont de sens qu'en live ; elles appartiennent à `gate.yaml`.

Le job `docker` ne pousse rien : il attrape les régressions de Dockerfile et de snapshot. Le rapport
d'évaluation est conservé en artefact `eval-ci-report` même en cas d'échec. Un run vert produit une
image locale au runner, pas un artefact déployable.

## Boucle 2 — Release live (`release.yml`)

La release est manuelle et protégée par l'environnement GitHub `azure` (reviewer obligatoire
recommandé). Elle s'authentifie par OIDC avec l'identité managée `id-eki-ci` créée par
`infra/terraform/ci.tf` : aucun secret Azure n'est stocké dans GitHub. Ses droits sont limités à
`Storage Blob Data Reader`, `Cognitive Services OpenAI User` et `AcrPush`.

Paramètres de lancement :

| Entrée | Valeurs | Défaut |
|---|---|---|
| `index_version` | `latest` ou `vYYYYMMDD-HHMMSS` | `latest` |
| `config` | `A` ou `production` | `production` |
| `per_category` | 0 = golden set complet (38 questions), sinon N par catégorie | `0` |

Déroulé :

1. validation stricte des entrées (aucune interpolation directe dans le shell) ;
2. test d'intégration RAGAS avant tout appel Azure ;
3. `azure/login` par OIDC ;
4. `eki pull-index --version <...> --out data/index/A` (snapshot vérifié, copie atomique) ;
5. évaluation live : `run_eval.py --config ... --providers evaluation/providers/azure.yaml --index data/index/A --tag release` ;
6. `eki gate evaluation/reports/metrics_release.json --gate-config evaluation/gate.yaml --baseline evaluation/baselines/live-A.json` ;
   puis, porte verte ou rouge, `eki publish-eval` envoie un évènement `eval_run` (métriques agrégées et
   verdict, sans texte de question) à Application Insights après une nouvelle authentification OIDC.
   L'étape ne bloque jamais la release et ne publie rien sans la variable
   `APPLICATIONINSIGHTS_CONNECTION_STRING` (requêtes dans `docs/RUNBOOK.md` §3) ;
7. `eki release-manifest` : écrit `release.json` dans le snapshot (commit, config, profil, empreinte
   du snapshot, modèles, empreinte des prompts, métriques de la porte) ;
8. build `eki-backend:<sha12>` avec `--build-arg INDEX_DIR=data/index/A`, puis scan Grype avant le push ;
9. nouvelle authentification OIDC (l'assertion initiale peut avoir expiré pendant l'évaluation), login ACR,
   push, relevé du digest `@sha256:...` ;
10. artefacts : rapports `*_release.*` et `release-manifest.json` ; le résumé du job affiche la commande
    de déploiement par digest.

La porte `evaluation/gate.yaml` s'applique à la moyenne des questions sourçables :

| Contrôle | Seuil |
|---|---|
| `faithfulness` | ≥ 0,70, et baisse ≤ 0,05 face à `live-A.json` |
| `answer_relevancy` | ≥ 0,60 |
| `citation_accuracy` | ≥ 0,90 |
| `answer_rate` | ≥ 0,80 (sinon un système qui s'abstient toujours passerait) |
| `ragas_samples` | ≥ 10 réponses notées par le juge |
| `acl_leaks` | 0 |
| `unit_test_failures` | 0 |
| `ragas_judge_failures` | ≤ 2 (exclues des moyennes) |
| latence p95 | ≤ 15 000 ms, comme le SLO de `docs/RUNBOOK.md` |

Un run `per_category` trop petit échoue volontairement sur `ragas_samples` : la release doit couvrir
le golden set complet. Le tag `eki-backend:<sha12>` est une commodité mutable ; c'est le digest qui
est immuable et qui doit être déployé. Le rapport live de référence sur 38 questions est
`evaluation/reports/metrics_live-A-38.json`.

### Traçabilité de l'image

L'image embarque le snapshot évalué et son `release.json`. Au démarrage, le runtime compare ce
record à ce qu'il s'apprête à servir (`backend/eki/release.py`) : une autre configuration, un autre
snapshot ou un autre modèle font échouer le démarrage. `GET /api/release` expose ce qui est réellement
servi. Une image ne peut donc pas être déployée « à peu près » avec la configuration validée.

## Boucle 3 — Déploiement (`40-deploy-backend.yml`)

Le déploiement n'est pas automatique. L'opérateur reprend le digest affiché par la release :

```bash
cd infra/ansible
../.venv/bin/ansible-playbook playbooks/40-deploy-backend.yml \
  -e eki_vm_host=<vm> \
  -e eki_backend_image=<acr>.azurecr.io/eki-backend@sha256:<digest>
```

Le playbook :

1. tire l'image ACR sur la VM et lit `/app/data/index/current/release.json` ;
2. refuse un `-e eki_config` différent de la configuration gatée ;
3. écrit `eki.env` avec la configuration gatée, l'endpoint, les identités et les modèles Azure ;
4. active la nouvelle API et nginx via `infra/ansible/files/activate-demo.sh` : conteneur non
   privilégié, système de fichiers en lecture seule, capabilities supprimées ; le conteneur précédent
   est conservé, et restauré si le nouveau ne répond pas ;
5. vérifie `https://<vm>/health/ready` depuis la machine de l'opérateur (`frontend` doit être vrai) ;
6. arrête l'ancien conteneur public une fois HTTPS validé.

Sans `-e eki_backend_image`, le playbook reconstruit l'image sur la VM depuis `data/index/A` : c'est
le chemin historique de développement, qui ne prouve pas la porte de release.

## Surveillance

`availability.yml` tourne toutes les heures et vérifie depuis l'extérieur ce que les alertes Azure ne
peuvent pas voir : une VM arrêtée n'envoie ni requête ni alerte. Le job interroge
`$EKI_PUBLIC_URL/health/ready` trois fois à 30 s d'intervalle et refuse un certificat TLS qui expire
dans moins de 14 jours (`certbot.timer` sur la VM). L'URL est surchargeable par la variable de dépôt
`EKI_PUBLIC_URL`.

## Sécurité et reproductibilité

- **Pas de secret dans Git** : OIDC pour Azure et `gitleaks` sur tout l'historique à chaque push ;
  sur la VM, les secrets d'authentification sont dans `/etc/eki/auth.env` (0600) et le jeton ACR
  éphémère (3 h) de l'opérateur n'est jamais stocké. Azure OpenAI est appelé sans clé, par Entra ID.
- **Moindre privilège** : `contents: read` en CI, `id-token: write` seulement pour la release,
  rôles Azure limités à Blob Reader, OpenAI User et AcrPush.
- **Dépendances vérifiées** : verrous hachés, `--require-hashes`, actions épinglées par SHA, images
  de base par digest, Dependabot hebdomadaire pour les actions, Docker et npm.
- **Chaîne d'approvisionnement** : `pip-audit`, `npm audit`, `gitleaks` et `checkov` bloquent la CI ;
  Grype bloque le build Docker en CI et le push ACR en release.
- **Images reproductibles** : Python 3.13 et Node 24 alignés entre CI, Dockerfile et verrous ;
  l'image tourne avec l'utilisateur 10001 et le conteneur est monté en lecture seule.

## Exploitation

Pour publier une version de la base de connaissances :

1. modifier le corpus, puis `eki ingest --config evaluation/configs/A.yaml --out data/index/A --storage azure`
   (embeddings Azure ; le manifeste est publié en dernier) ;
2. lancer *Release* avec `index_version=latest` et la configuration voulue ;
3. vérifier la porte, le scan et le digest dans le résumé du job ;
4. déployer ce digest avec le playbook Ansible ;
5. contrôler `GET /api/release` et `https://<vm>/health/ready`.

Limites assumées : la démonstration utilise une VM (ADR-005), le Container App reste optionnel ;
`production.yaml` réutilise l'index A, une configuration B devrait publier son propre index ; le
déploiement et le rollback sont opérés par Ansible, pas par un orchestrateur.
