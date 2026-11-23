# ADR-002 — Déploiement Azure : Terraform + Ansible, Container Apps et Blob

**Date** : 23 novembre 2026 · **Statut** : accepté · **Décision** : demande explicite d'Amine
**Remplace** : la ligne J11 de `docs/TASKS.md` (scripts Azure CLI) et l'exclusion
« Terraform complet » de la section P2.

## Contexte

Le cahier des charges prévoit un déploiement Azure léger en J11-J12 : Blob pour le corpus,
Container Apps Consumption (min 0, max 1), secrets et health check. Le backlog J1 parlait de
scripts Azure CLI, et la section P2 rangeait « Terraform complet » hors périmètre.

L'équipe demande désormais :

- une infrastructure contrôlée par **Terraform** et **Ansible** ;
- des **conteneurs Azure** pour les services (Container Apps, conformément à J11) ;
- **Azure Blob Storage** comme base de connaissances ;
- **Azure OpenAI obligatoire** pour la génération et les embeddings (pas de repli Ollama).

`docs/TASKS.md` est mis à jour en conséquence ; `docs/ADR-001-cadrage-v2.md` reste inchangé.

## Contrainte de région (constatée le 23/11/2026)

La policy d'abonnement `sys.regionrestriction` (« Allowed resource deployment regions »)
n'autorise que `denmarkeast`, `austriaeast`, `switzerlandnorth`, `germanywestcentral` et
`italynorth`. Le premier `apply` en `swedencentral` a donc été refusé (403
`RequestDisallowedByAzure`) pour toutes les ressources régionales. Les ressources partielles
(RG, budget, suffixe aléatoire) ont été détruites avant de replanifier en
`germanywestcentral`. `denmarkeast` et `austriaeast` ne supportent pas l'API Azure OpenAI.

## Décisions

| Sujet | Décision |
|---|---|
| IaC | **Terraform** provisionne le resource group, l'ACR, le stockage Blob, Log Analytics, l'environnement Container Apps, Azure OpenAI, Key Vault, les identités managées, les rôles RBAC et le budget. |
| Orchestration | **Ansible** exécute les prérequis (providers, gate de quota), `plan`, `apply`, le smoke test et `destroy`. Aucun secret n'est stocké dans le dépôt. |
| Services | **Azure Container Apps** (Consumption), ingress externe, min 0 / max 1 pour l'API à venir ; l'environnement est créé maintenant, l'application sera ajoutée après J4. |
| Base de connaissances | **Azure Blob Storage** privé, conteneurs `corpus` et `index` ; clé partagée activée pour la gestion Terraform (limitation du provider), accès applicatif Entra ID uniquement. |
| Génération | **Azure OpenAI gpt-4.1-mini**, déploiement `chat`, SKU `GlobalStandard`, 50k TPM (quota 200k). |
| Embeddings | **text-embedding-3-small**, déploiement `embeddings`, SKU `GlobalStandard`, 120k TPM (quota 1M). |
| Région | **`germanywestcentral`** (région autorisée par la policy d'abonnement). Le quota chat et embeddings y a été vérifié sur l'abonnement « Azure for Students ». |
| Authentification | Identités managées + RBAC ; `local_auth_enabled = false` sur Azure OpenAI ; Key Vault en RBAC. |
| État Terraform | État local (`infra/terraform/terraform.tfstate`, ignoré par Git) pour ce déploiement étudiant. Le backend distant Azure Storage est un travail P2 documenté. |
| Budget | Alertes 25/50/75/90/100 USD sur `rg-eki`, Log Analytics plafonné à 1 Go/jour. |

## Preuves de capacité (23/11/2026)

`az cognitiveservices usage list -l germanywestcentral` sur l'abonnement étudiant :

- `OpenAI.GlobalStandard.gpt4.1-mini` : limite **200** (milliers de tokens/minute), courante 0 ;
- `OpenAI.GlobalStandard.gpt-4o-mini` : limite **0** → `gpt-4o-mini` est indisponible dans les régions autorisées ;
- `OpenAI.GlobalStandard.text-embedding-3-small` : limite **1000**, courante 0 ;
- `OpenAI.DataZoneStandard.text-embedding-3-small` : limite **1000** (option UE disponible pour les embeddings).

Choix : `gpt-4.1-mini` en `GlobalStandard` et `text-embedding-3-small` en `GlobalStandard`.
Le SKU `GlobalStandard` peut traiter les données hors de l'UE ; si une résidence UE stricte est
exigée, les embeddings peuvent passer en `DataZoneStandard` (disponible en Allemagne et en Italie),
mais le chat n'a pas de quota `DataZoneStandard` sur cet abonnement. Le bootstrap Ansible refuse de
continuer si ces quotas retombent à zéro.

## Architecture cible

```
Terraform
  rg-eki (germanywestcentral)
  ├── ACR Basic (acreki<6>)
  ├── StorageV2 LRS (steki<6>)
  │   ├── corpus/   documents <scope>/...
  │   └── index/    snapshots FAISS versionnés
  ├── Log Analytics (log-eki) + diagnostics audit/métriques
  ├── Container Apps Environment (cae-eki), pas encore d'app
  ├── Azure OpenAI (aoai-eki-<6>)
  │   ├── chat        gpt-4.1-mini 2025-04-14, GlobalStandard 50k TPM
  │   └── embeddings  text-embedding-3-small v1, GlobalStandard 120k TPM
  ├── Key Vault RBAC (kv-eki-<6>)
  ├── id-eki-api     AcrPull, Blob Reader, OpenAI User, KV Secrets User
  ├── id-eki-ingest  Blob Contributor, OpenAI User
  └── budget-eki     25/50/75/90/100 USD

Ansible
  00-bootstrap → providers + gate quota OpenAI + contexte
  10-plan      → init/fmt/validate/plan, plan sauvegardé, zéro ressource
  20-apply     → confirmation explicite, apply, outputs
  30-smoke     → ressources + appels chat/embeddings réels
  99-destroy   → confirmation explicite, destruction complète
```

## Conséquences

- `infra/` n'est plus un dossier de scripts Azure CLI : il contient `terraform/` et `ansible/`.
- La ligne J11 de `docs/TASKS.md` est reformulée ; « Terraform complet » n'est plus exclu en P2
  (seul le backend distant / multi-environnements reste P2).
- La policy d'abonnement interdit `swedencentral` et toute région hors de la liste autorisée ;
  les scripts et la documentation utilisent désormais `germanywestcentral`.
- Le chat utilise `gpt-4.1-mini` au lieu de `gpt-4o-mini` : c'est le seul modèle de chat avec
  quota (200k TPM) dans les régions autorisées. Les benchmarks A/B devront être relus avec ce
  modèle.
- `GlobalStandard` peut traiter les données hors de l'UE. Pour une résidence UE stricte, passer
  les embeddings en `DataZoneStandard` (Allemagne/Italie) et rouvrir la question du chat.
- L'adaptateur EMBEDDINGS Azure (J11) devra produire des vecteurs **1536 dimensions** et l'index
  FAISS devra être reconstruit avec ce modèle ; l'index bge-m3 (1024 dimensions) est incompatible.
- L'adaptateur LLM `azure:chat` devra utiliser l'authentification Entra ID (identité managée),
  pas une clé API, puisque `local_auth_enabled = false`.
- Le stockage Blob reste géré avec une clé partagée pour les opérations Terraform (limitation du
  provider `azurerm` sur le data plane) ; l'accès applicatif est Entra ID uniquement. Le refactor
  vers un flux sans clé (`azapi` ou provider équivalent) reste P2.
- L'API et son Container App ne sont pas encore déployés : ce lot est **infrastructure seulement**.
  Le smoke test vérifie donc l'infrastructure et les modèles, pas `/api/query`.
- Les endpoints restent publics mais protégés par Entra ID/RBAC ; aucun VNet ni Private Endpoint
  en v1. Cette limite sera documentée dans le rapport.
- Coût attendu à vide : ACR Basic ≈ 5 USD/mois, stockage et Key Vault quelques centimes,
  Log Analytics plafonné, Azure OpenAI à l'usage. Les crédits de 200 USD couvrent largement la
  démonstration.

## Références

- `docs/TASKS.md` J11-J12, P2
- `docs/ADR-001-cadrage-v2.md` (§Plan B, Fallback C devenu obsolète par cette décision)
- `infra/README.md` (commandes et limites)
