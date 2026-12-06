output "subscription_id" {
  description = "Subscription used by this deployment."
  value       = data.azurerm_client_config.current.subscription_id
}

output "tenant_id" {
  description = "Entra ID tenant."
  value       = data.azurerm_client_config.current.tenant_id
}

output "resource_group_name" {
  value = azurerm_resource_group.main.name
}

output "location" {
  value = azurerm_resource_group.main.location
}

output "acr_name" {
  value = azurerm_container_registry.main.name
}

output "acr_login_server" {
  value = azurerm_container_registry.main.login_server
}

output "storage_account_name" {
  value = azurerm_storage_account.kb.name
}

output "storage_blob_endpoint" {
  value = azurerm_storage_account.kb.primary_blob_endpoint
}

output "corpus_container" {
  value = azurerm_storage_container.corpus.name
}

output "index_container" {
  value = azurerm_storage_container.index.name
}

output "openai_account_name" {
  value = azurerm_cognitive_account.openai.name
}

output "openai_endpoint" {
  value = azurerm_cognitive_account.openai.endpoint
}

output "openai_chat_deployment" {
  value = azurerm_cognitive_deployment.chat.name
}

output "openai_embedding_deployment" {
  value = azurerm_cognitive_deployment.embeddings.name
}

output "openai_judge_deployment" {
  description = "RAGAS judge deployment name, null when openai_judge_enabled is false."
  value       = one(azurerm_cognitive_deployment.judge[*].name)
}

output "container_apps_environment_name" {
  value = azurerm_container_app_environment.main.name
}

output "container_apps_environment_id" {
  value = azurerm_container_app_environment.main.id
}

output "key_vault_name" {
  value = azurerm_key_vault.main.name
}

output "key_vault_uri" {
  value = azurerm_key_vault.main.vault_uri
}

output "api_identity_client_id" {
  value = azurerm_user_assigned_identity.api.client_id
}

output "ingest_identity_client_id" {
  value = azurerm_user_assigned_identity.ingest.client_id
}

output "budget_name" {
  value = azurerm_consumption_budget_resource_group.main.name
}

output "container_app_fqdn" {
  description = "Public FQDN of the optional Container Apps backend (null when disabled)."
  value       = try(azurerm_container_app.backend[0].ingress[0].fqdn, null)
}

output "app_insights_connection_string" {
  description = "Set as APPLICATIONINSIGHTS_CONNECTION_STRING on the API. Not a credential: ingestion requires Entra ID."
  value       = var.enable_app_insights ? azurerm_application_insights.main[0].connection_string : ""
  sensitive   = true
}
