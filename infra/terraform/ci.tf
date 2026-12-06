# -----------------------------------------------------------------------------
# GitHub Actions -> Azure without a stored secret (OIDC federated credential).
# Used by .github/workflows/release.yml in the GitHub environment `azure`:
# pulls the index snapshot, runs the live smoke evaluation, pushes the gated image.
# -----------------------------------------------------------------------------
variable "github_repository" {
  description = "owner/name of the GitHub repository allowed to log in as id-eki-ci. Null disables the CI identity."
  type        = string
  default     = "isMarouaneBen/rag-cloud-project"
}

variable "github_environment" {
  description = "GitHub environment whose jobs may use the CI identity (protect it with required reviewers)."
  type        = string
  default     = "azure"
}

variable "github_owner_id" {
  description = "Numeric GitHub owner ID included in the repository's immutable OIDC subject."
  type        = string
  default     = "188563475"
}

variable "github_repository_id" {
  description = "Numeric GitHub repository ID included in the immutable OIDC subject."
  type        = string
  default     = "1434627266"
}

locals {
  enable_ci_identity     = var.github_repository != null && var.github_repository != ""
  github_oidc_repository = local.enable_ci_identity ? "${split("/", var.github_repository)[0]}@${var.github_owner_id}/${split("/", var.github_repository)[1]}@${var.github_repository_id}" : ""
}

resource "azurerm_user_assigned_identity" "ci" {
  count               = local.enable_ci_identity ? 1 : 0
  name                = "id-eki-ci"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "github" {
  count               = local.enable_ci_identity ? 1 : 0
  name                = "github-${var.github_environment}"
  resource_group_name = azurerm_resource_group.main.name
  parent_id           = azurerm_user_assigned_identity.ci[0].id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://token.actions.githubusercontent.com"
  subject             = "repo:${local.github_oidc_repository}:environment:${var.github_environment}"
}

# Least privilege: read snapshots, call the models for the evaluation, push images.
resource "azurerm_role_assignment" "ci_blob_reader" {
  count                = local.enable_ci_identity ? 1 : 0
  scope                = azurerm_storage_account.kb.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = azurerm_user_assigned_identity.ci[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "ci_openai_user" {
  count                = local.enable_ci_identity ? 1 : 0
  scope                = azurerm_cognitive_account.openai.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = azurerm_user_assigned_identity.ci[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "ci_acr_push" {
  count                = local.enable_ci_identity ? 1 : 0
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPush"
  principal_id         = azurerm_user_assigned_identity.ci[0].principal_id
  principal_type       = "ServicePrincipal"
}

# Each release evaluation becomes an eval_run event in Application Insights (eki publish-eval).
# Ingestion is Entra ID only: without this data role the upload is refused.
resource "azurerm_role_assignment" "ci_app_insights_publisher" {
  count                = local.enable_ci_identity && var.enable_app_insights ? 1 : 0
  scope                = azurerm_application_insights.main[0].id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_user_assigned_identity.ci[0].principal_id
  principal_type       = "ServicePrincipal"
}

# Manual backfill of earlier reports (eki publish-eval --source backfill). Owner rights do not
# include this data action.
resource "azurerm_role_assignment" "operator_app_insights_publisher" {
  count                = var.enable_app_insights && var.operator_object_id != null && var.operator_object_id != "" ? 1 : 0
  scope                = azurerm_application_insights.main[0].id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = var.operator_object_id
  principal_type       = "User"
}

# The operator deploys gated images from ACR (40-deploy-backend.yml, eki_backend_image).
resource "azurerm_role_assignment" "operator_acr_pull" {
  count                = var.operator_object_id != null && var.operator_object_id != "" ? 1 : 0
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPull"
  principal_id         = var.operator_object_id
  principal_type       = "User"
}

output "ci_identity_client_id" {
  description = "Set as the GitHub variable AZURE_CLIENT_ID of the `azure` environment."
  value       = try(azurerm_user_assigned_identity.ci[0].client_id, null)
}
