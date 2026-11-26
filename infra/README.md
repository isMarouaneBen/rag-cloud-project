# Infrastructure Azure — Terraform + Ansible

Cette pile déploie l'infrastructure de la plateforme **Enterprise Knowledge Intelligence**
sur Azure, conformément à `docs/ADR-002-deployment-terraform-ansible.md`.

> **Périmètre actuel** : infrastructure uniquement (pas encore de Container App applicative).
> L'API FastAPI (J4), l'adaptateur Blob et l'image Docker seront branchés en J11.
> L'adaptateur embeddings Azure et le chat Entra ID sont implémentés en J2 ; leur validation
> réelle nécessite l'endpoint provisionné et une identité autorisée. Le stockage Blob, l'environnement Container Apps, l'ACR et
> Azure OpenAI sont prêts pour cette étape.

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

Pour relire les sorties Terraform :

```bash
cd infra/terraform
terraform output
```

## État Terraform

L'état est **local** (`infra/terraform/terraform.tfstate`, ignoré par Git) pour ce déploiement
étudiant. Le backend distant Azure Storage est documenté en commentaire dans `versions.tf` et
reste un travail P2 (multi-environnements / CI). Ne jamais committer le state : il peut contenir
des valeurs sensibles.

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

1. **API livrée, Container App absent** : `eki serve` fournit `/health`, `/auth/login`, `/api/query`
   et sert le frontend depuis la même image (`Dockerfile` multi-étapes) ; aucun Container App n'est créé.
2. **Adaptateur Blob absent** : `adapters/storage/` ne contient que `local_fs.py` ; à écrire en J11
   avec `azure-storage-blob` + `azure-identity` (identité managée).
3. **Adaptateur embeddings Azure implémenté en J2** : `azure:embeddings` produit des vecteurs
   normalisés de 1536 dimensions ; reconstruire tout ancien index bge-m3. La recette live
   reste à exécuter, voir `docs/J2-ingestion.md`.
4. **Adaptateur LLM Azure** : `PydanticAILLM` utilise désormais Entra ID pour `azure:chat`,
   avec `AZURE_OPENAI_ENDPOINT` issu de la sortie Terraform `openai_endpoint` ; sans clé API.
5. **Container App** : à ajouter dans Terraform en J11 (image ACR, identité `id-eki-api`, ingress
   8000, min 0 / max 1, probe `/health`, secrets `EKI_JWT_SECRET` et `EKI_DEMO_PASSWORD_*` depuis
   Key Vault, `EKI_ENV=prod`, `EKI_CONFIG=production.yaml`). Static Web Apps (J12) devient optionnel.
6. **Corpus** : 14 documents synthétiques livrés localement en J2 ; upload Blob prévu en J11.

> **Note (provider)** : la gestion Terraform du storage Blob nécessite actuellement la clé
> partagée (`azurerm_storage_account`). Le refactor vers un provider data-plane dédié
> (`azapi`) pour garder `allowSharedKeyAccess = false` est prévu en P2.
