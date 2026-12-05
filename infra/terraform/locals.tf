locals {
  suffix = random_string.suffix.result

  resource_group_name        = "rg-${var.project}"
  acr_name                   = "acr${var.project}${local.suffix}"
  storage_account_name       = "st${var.project}${local.suffix}"
  openai_account_name        = "aoai-${var.project}-${local.suffix}"
  key_vault_name             = "kv-${var.project}-${local.suffix}"
  log_analytics_name         = "log-${var.project}"
  app_insights_name          = "appi-${var.project}"
  action_group_name          = "ag-${var.project}-ops"
  container_apps_environment = "cae-${var.project}"
  budget_name                = "budget-${var.project}"
  api_identity_name          = "id-${var.project}-api"
  ingest_identity_name       = "id-${var.project}-ingest"
  corpus_container_name      = "corpus"
  index_container_name       = "index"

  tags = {
    project     = var.project
    owner       = var.owner
    environment = var.environment
    expires     = var.expires_on
    managed_by  = "terraform"
  }
}
