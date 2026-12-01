resource "random_string" "suffix" {
  length  = 6
  lower   = true
  upper   = false
  numeric = true
  special = false
}

resource "azurerm_resource_group" "main" {
  name     = local.resource_group_name
  location = var.location
  tags     = local.tags
}

# ---------------------------------------------------------------------------
# Container images: built later with `az acr build`; no Container App yet.
# ---------------------------------------------------------------------------
resource "azurerm_container_registry" "main" {
  name                          = local.acr_name
  resource_group_name           = azurerm_resource_group.main.name
  location                      = azurerm_resource_group.main.location
  sku                           = "Basic"
  admin_enabled                 = false
  public_network_access_enabled = true
  tags                          = local.tags
}

# ---------------------------------------------------------------------------
# Knowledge base: private Blob containers. The application uses Entra ID only;
# the shared key stays enabled because the AzureRM provider refreshes queue
# properties with key auth and cannot manage a key-disabled account. Keyless
# Terraform management (azapi) is a documented P2 refactor.
# corpus/<scope>/... holds the source documents; index/ holds FAISS snapshots.
# ---------------------------------------------------------------------------
resource "azurerm_storage_account" "kb" {
  name                            = local.storage_account_name
  resource_group_name             = azurerm_resource_group.main.name
  location                        = azurerm_resource_group.main.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = true
  public_network_access_enabled   = true
  is_hns_enabled                  = false

  blob_properties {
    versioning_enabled = true

    delete_retention_policy {
      days = 7
    }

    container_delete_retention_policy {
      days = 7
    }
  }

  network_rules {
    default_action = "Allow"
    bypass         = ["AzureServices"]
  }

  # The provider does not persist the default Allow rule set in state, which
  # otherwise produces a perpetual add-network_rules diff on every plan.
  lifecycle {
    ignore_changes = [network_rules]
  }

  tags = local.tags
}

resource "azurerm_storage_container" "corpus" {
  name                  = local.corpus_container_name
  storage_account_id    = azurerm_storage_account.kb.id
  container_access_type = "private"
}

resource "azurerm_storage_container" "index" {
  name                  = local.index_container_name
  storage_account_id    = azurerm_storage_account.kb.id
  container_access_type = "private"
}

# ---------------------------------------------------------------------------
# Logs and the Container Apps Consumption environment (app added in J11/J12).
# ---------------------------------------------------------------------------
resource "azurerm_log_analytics_workspace" "main" {
  name                = local.log_analytics_name
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "PerGB2018"
  retention_in_days   = var.log_retention_days
  daily_quota_gb      = var.log_daily_quota_gb
  tags                = local.tags
}

resource "azurerm_container_app_environment" "main" {
  name                       = local.container_apps_environment
  resource_group_name        = azurerm_resource_group.main.name
  location                   = azurerm_resource_group.main.location
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  tags                       = local.tags

  lifecycle {
    # Azure injects the default Consumption workload profile; the provider
    # otherwise plans to remove it on every run.
    ignore_changes = [workload_profile]
  }
}
