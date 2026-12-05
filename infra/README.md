# Infrastructure Azure — Terraform + Ansible

Cette pile déploie l'infrastructure de la plateforme **Enterprise Knowledge Intelligence**
sur Azure, conformément à `docs/ADR-002-deployment-terraform-ansible.md`.

> **Périmètre actuel** : infrastructure Azure + déploiement applicatif sur la VM de démonstration.
> Le backend FastAPI sécurisé (JWT, ACL serveur, citations/abstention) et le frontend React
> sont servis par la même image (`Dockerfile` multi-étapes) et déployés par
> `playbooks/40-deploy-backend.yml` sur `amine-lab-vm`, hors state Terraform.
> Le Container App Terraform est optionnel et désactivé par défaut (`enable_container_app=false`) ;
> la VM Terraform aussi (`enable_vm=false`). L'environnement Container Apps reste provisionné
> pour la variante cloud.

## Architecture déployée

| Ressource | Nom | Rôle |
|---|---|---|
| Resource group | `rg-eki` | Conteneur logique, tags `project=eki`, `owner=student`, `expires=2026-12-06` |
| Azure Container Registry | `acreki<6>` | Images Docker de l'API (Basic, admin désactivé) |
| Storage Account | `steki<6>` | Base de connaissances, LRS, TLS 1.2, clé partagée activée (limitation Terraform/AzureRM), accès applicatif Entra ID uniquement |
| Blob containers | `corpus`, `index` | Documents sources privés et snapshots FAISS privés |
| Log Analytics | `log-eki` | Logs et métriques, rétention 30 j, plafond 1 Go/jour |
| Container Apps Environment | `cae-eki` | Consumption, prêt pour l'API (min 0 / max 1 à venir) |
| Azure OpenAI | `aoai-eki-<6>` | `chat` = gpt-4.1-mini (GlobalStandard), `embeddings` = text-embedding-3-small (GlobalStandard) |
| Key Vault | `kv-eki-<6>` | RBAC uniquement, secrets de l'API à venir |
| Identités managées | `id-eki-api`, `id-eki-ingest` | AcrPull / Blob Reader / OpenAI User pour l'API ; Blob Contributor / OpenAI User pour l'ingestion |
| Budget | `budget-eki` | Alertes 25/50/75/90/100 USD sur `rg-eki` |
| VM applicative | `amine-lab-vm` | nginx HTTPS (443), redirection HTTP (80), API privée et accès local sur 8001 |
| Container App (option) | `eki-backend` | Désactivé par défaut ; image ACR, identité `id-eki-api`, min 0 / max 1 |

Région : **`germanywestcentral`**. La policy d'abonnement `sys.regionrestriction` n'autorise que
`denmarkeast`, `austriaeast`, `switzerlandnorth`, `germanywestcentral` et `italynorth` ;
`swedencentral` a été refusé au premier apply. `denmarkeast` et `austriaeast` n'exposent pas
l'API Azure OpenAI. Quotas vérifiés en Allemagne : 200k TPM pour `gpt-4.1-mini`
(`GlobalStandard`) et 1M TPM pour `text-embedding-3-small` (`GlobalStandard`). `gpt-4o-mini` a
un quota nul dans toutes les régions autorisées : ne pas le réintroduire sans revérifier.

## Prérequis

- `az` connecté (`az login`) sur l'abonnement étudiant.
- Terraform >= 1.9 dans le `PATH` (le binaire utilisateur est dans `~/.local/bin/terraform`).
- Ansible installé dans `infra/.venv` :

```bash
cd infra
python3 -m venv .venv
.venv/bin/pip install -r ansible/requirements.txt
```

## Commandes (dans l'ordre)

Toujours depuis `infra/ansible` :

```bash
../.venv/bin/ansible-playbook playbooks/00-bootstrap.yml
../.venv/bin/ansible-playbook playbooks/10-plan.yml
less ../generated/terraform-plan.txt          # revue humaine obligatoire
../.venv/bin/ansible-playbook playbooks/20-apply.yml -e confirm_apply=true
../.venv/bin/ansible-playbook playbooks/30-smoke.yml
../.venv/bin/ansible-playbook playbooks/40-deploy-backend.yml \
  -e eki_vm_host=eki-backend-demo-amine.denmarkeast.cloudapp.azure.com
```

- `00-bootstrap.yml` : vérifie `az`, enregistre les providers Azure, refuse de continuer si le
  quota Azure OpenAI est absent (décision « Azure OpenAI mandatory »), écrit
  `infra/generated/azure-context.json`.
- `10-plan.yml` : `terraform init`, `fmt -check`, `validate`, `plan`; écrit le plan lisible dans
  `infra/generated/terraform-plan.txt`. **Aucune ressource facturable n'est créée.**
- `20-apply.yml` : refuse de s'exécuter sans `-e confirm_apply=true`; applique le plan et écrit
  `infra/generated/outputs.json`.
- `30-smoke.yml` : vérifie RG, ACR, Blob (`corpus`, `index`), déploiements OpenAI, Container Apps
  Environment, Key Vault, budget, puis effectue un appel chat et un appel embeddings réels.
- `99-destroy.yml` : refuse de s'exécuter sans `-e confirm_destroy=true`; détruit tout ce que
  Terraform gère (le corpus Blob est perdu). À utiliser en fin de projet.
- `40-deploy-backend.yml` : construit l'image backend avec l'index Azure (`data/index/A`),
  déploie `eki serve` avec JWT/demo passwords persistés dans `/etc/eki/auth.env`, puis le
  frontend React (construit dans l'image multi-étapes) derrière nginx. Prérequis local : le
  snapshot `data/index/A` construit avec `azure:embeddings`.

`operator_object_id` et `budget_contact_emails` sont **obligatoires** : ils empêchent un
`terraform apply` lancé hors Ansible de révoquer les rôles de l'opérateur et les alertes budget.
Les playbooks les fournissent via `TF_VAR_*` ; un plan/apply manuel doit donc soit passer par
`10-plan.yml`/`20-apply.yml`, soit définir ces deux variables explicitement.

Pour relire les sorties Terraform :

```bash
cd infra/terraform
terraform output
```

## CI/CD et RAGOps

Trois boucles, de la moins chère à la plus chère :

| Boucle | Déclencheur | Ce qui est vérifié | Azure |
|---|---|---|---|
| `ci.yml` | chaque push / PR | lint, tests, évaluation hors ligne + `gate-offline.yaml` (fuites ACL, abstention), build Docker | non |
| `release.yml` | manuel (`workflow_dispatch`, environnement `azure`) | index publié, évaluation live (smoke, RAGAS), `gate.yaml` complet, push `eki-backend:<sha>` dans l'ACR | oui (OIDC, `id-eki-ci`) |
| `40-deploy-backend.yml` | opérateur | déploie l'image validée, retour arrière automatique | oui (`az login`) |

**Cycle d'une version de la base de connaissances :**

1. Corpus modifié → `eki ingest --config evaluation/configs/A.yaml --out data/index/A --storage azure`
   (embeddings Azure ; publie le corpus et le snapshot `index/<vYYYYMMDD-HHMMSS>/`, manifest en dernier).
2. GitHub → Actions → *Release* → `index_version=latest`, `config=A` ou `production`. Le job
   récupère le snapshot (`eki pull-index`), évalue les 30 questions du golden set (quelques
   centimes, `cost_usd` dans le rapport), applique `evaluation/gate.yaml` et ne pousse l'image que
   si la porte est verte. La porte exige au moins 10 réponses notées par RAGAS et un taux de
   réponse ≥ 0,80 sur les questions sourçables : un échantillon réduit (`per_category`) échoue.
3. Déploiement de l'image validée, **par digest** (commande affichée dans le résumé du job) :
   `ansible-playbook playbooks/40-deploy-backend.yml -e eki_vm_host=<vm> -e eki_backend_image=<acr>.azurecr.io/eki-backend@sha256:<digest>`.
   L'image embarque `release.json` (commit, config, SHA-256 du snapshot, modèles, empreinte des
   prompts, métriques de la porte) : le playbook en lit la config validée (un `-e eki_config`
   différent est refusé) et l'API refuse de démarrer si la config, le snapshot ou le modèle
   diffèrent ; le retour arrière automatique garde alors l'ancienne version. Une fois connecté,
   `GET /api/release` montre ce qui est réellement servi.
   Sans `eki_backend_image`, le playbook reconstruit l'image sur la VM depuis `data/index/A` (chemin historique).

**Durcissement :** le conteneur API tourne sans privilèges (utilisateur 10001, système de fichiers
en lecture seule, aucune capacité Linux, `no-new-privileges`), derrière nginx (HSTS, limites de
débit par IP sur `/auth/login` et `/api/`, corps ≤ 32 Ko) ; l'API pose elle-même CSP, `nosniff`,
`X-Frame-Options` et `Referrer-Policy`. Le playbook active les mises à jour de sécurité
automatiques et n'autorise SSH que par clé (pas de mot de passe ni de connexion root) ; le pare-feu
reste le NSG Azure. Ansible accepte une clé d'hôte nouvelle une fois et refuse une clé modifiée.

**Mise en place (une fois) :** `20-apply.yml` crée `id-eki-ci` (Blob Reader, OpenAI User, AcrPush) et
son identifiant fédéré GitHub `repo:<owner>@<owner_id>/<repo>@<repo_id>:environment:azure` (`ci.tf`).
Les variables `github_owner_id` et `github_repository_id` doivent correspondre aux IDs numériques
du sujet OIDC affiché par GitHub Actions ; Azure exige une correspondance exacte du sujet.
Créer ensuite
l'environnement GitHub `azure` (relecteur obligatoire conseillé) avec les variables listées en tête
de `.github/workflows/release.yml` : uniquement des identifiants et URL, aucun secret.

**Baseline live :** après la première évaluation complète de A
(`python evaluation/run_eval.py --providers evaluation/providers/azure.yaml --index data/index/A --tag A`),
copier `evaluation/reports/metrics_A.json` vers `evaluation/baselines/live-A.json` et le committer :
`release.yml` l'utilise alors pour bloquer toute régression de faithfulness (> 0,05).

## État Terraform

L'état est **local** (`infra/terraform/terraform.tfstate`, ignoré par Git) pour ce déploiement
étudiant. Le backend distant Azure Storage est documenté en commentaire dans `versions.tf` et
reste un travail P2 (multi-environnements / CI). Ne jamais committer le state : il peut contenir
des valeurs sensibles.

La VM Terraform est désactivée par défaut (`enable_vm=false`). Les ressources réseau de
l'ancienne tentative sans VM (`rg-eki-vnet`, `srv`, `rg-eki-nic`, `rg-eki-pip`) ont été
supprimées et le state n'en contient plus. La démo reste servie par `amine-lab-vm`, qui est
configurée par Ansible mais n'est pas gérée par Terraform.

## Sécurité et coûts

- Aucun secret dans Git. Azure OpenAI accepte uniquement l'authentification Entra ID
  (`local_auth_enabled = false`) ; les identités managées reçoivent le rôle
  `Cognitive Services OpenAI User`.
- Stockage Blob : aucun accès public, TLS 1.2 ; `shared_access_key_enabled = true` permet à
  Terraform de gérer le compte (limitation provider), accès applicatif Entra ID uniquement via
  l'identité managée ; l'opérateur humain reçoit `Storage Blob Data Contributor` pour les uploads
  Ansible futurs.
- Key Vault : RBAC uniquement, purge protection désactivée (projet étudiant).
- Réseau : endpoints publics protégés par Entra ID et RBAC. Pas de VNet ni de Private Endpoint en
  v1 (coût et complexité) ; à documenter comme limite dans le rapport.
- Coût de garde : ACR Basic ≈ 5 USD/mois, Log Analytics plafonné à 1 Go/jour, Azure OpenAI facturé
  à l'usage (gpt-4.1-mini ≈ 0,40/1,60 USD par million de tokens, embeddings ≈ 0,02 USD par million ;
  tarifs indicatifs à revérifier sur la calculatrice Azure).
  Container Apps Environment et Key Vault sont négligeables tant qu'aucune app ne tourne. Budget
  alertes à 25/50/75/90/100 USD.
- Les diagnostics journalisent les audits et métriques, **pas** le contenu des prompts ni des
  documents (catégorie `Audit` uniquement pour OpenAI).

## Limites connues / prochaines étapes

1. **Container App** : le chemin Terraform est prêt mais désactivé ; la démo live tourne sur la
   VM. Ses secrets passent encore par des variables Terraform sensibles (Key Vault à brancher). L'image poussée dans ACR doit être reconstruite avec `--build-arg INDEX_DIR=data/index/A`
   (embeddings Azure 1536 dimensions) avant activation.
2. **Index local vs cloud** : `data/index/current` (bge-m3, 1024 dims) sert au développement local ;
   `data/index/A` (Azure, 1536 dims) est le snapshot cloud. Ne pas mélanger les deux.
3. **HTTPS** : le nom DNS public de la VM doit pointer vers son IP. Le NSG doit autoriser TCP 80
   (validation ACME et redirection) et 443 (application). Certbot renouvelle le certificat et
   recharge nginx via un hook. Le backend reste accessible en local sur 127.0.0.1:8001.
4. **State Terraform** : local et non partagé ; le backend distant reste P2.
5. **VM** : `vm.tf` est optionnel (`enable_vm=false` par défaut). Pour l'activer, passer
   `enable_vm=true` et `vm_ssh_allowed_cidr=<cidr>` ; la NSG n'ouvre que 80/443 à Internet et
   SSH depuis ce CIDR. La démo utilise `amine-lab-vm` (hors state).
6. **SSH de la VM lab** : la NSG `amine-lab-vmNSG` autorise encore SSH depuis Internet ; la
   restreindre à l'IP de l'opérateur (ou passer par Bastion) avant la démonstration finale.
7. **Static website** : le frontend React est prévu pour le même origin que l'API ; le site
   statique Blob (`$web`) ne peut pas proxifier `/api` et `/auth` et n'est pas la cible de démo.
7. **Adaptateur Blob** : `eki ingest --storage azure` téléverse le corpus (`corpus/<scope>/…`) et le
   snapshot (`index/<version>/…`) avec Entra ID (`AZURE_STORAGE_BLOB_ENDPOINT`). L'API lit encore
   le snapshot copié dans l'image, pas directement depuis Blob.

> **Note (provider)** : la gestion Terraform du storage Blob nécessite actuellement la clé
> partagée (`azurerm_storage_account`). Le refactor vers un provider data-plane dédié
> (`azapi`) pour garder `allowSharedKeyAccess = false` est prévu en P2.
