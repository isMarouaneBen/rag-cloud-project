# Azure OpenAI: keyless (local auth disabled), quota verified in
# germanywestcentral. The subscription policy blocks swedencentral and the other
# non-listed regions. gpt-4.1-mini uses GlobalStandard because it is the only
# chat model with quota in the allowed regions (gpt-4o-mini has 0 TPM);
# text-embedding-3-small also uses GlobalStandard.
resource "azurerm_cognitive_account" "openai" {
  name                          = local.openai_account_name
  resource_group_name           = azurerm_resource_group.main.name
  location                      = azurerm_resource_group.main.location
  kind                          = "OpenAI"
  sku_name                      = "S0"
  custom_subdomain_name         = local.openai_account_name
  local_auth_enabled            = false
  public_network_access_enabled = true
  tags                          = local.tags
}

resource "azurerm_cognitive_deployment" "chat" {
  name                 = "chat"
  cognitive_account_id = azurerm_cognitive_account.openai.id

  model {
    format  = "OpenAI"
    name    = var.openai_chat_model
    version = var.openai_chat_version
  }

  sku {
    name     = var.openai_chat_sku
    capacity = var.openai_chat_capacity
  }
}

resource "azurerm_cognitive_deployment" "embeddings" {
  name                 = "embeddings"
  cognitive_account_id = azurerm_cognitive_account.openai.id

  model {
    format  = "OpenAI"
    name    = var.openai_embedding_model
    version = var.openai_embedding_version
  }

  sku {
    name     = var.openai_embedding_sku
    capacity = var.openai_embedding_capacity
  }
}

# Independent RAGAS judge (evaluation only, never called by the API). Without it
# the generator grades its own answers (judge_is_generator in the reports).
# Off by default: its quota has not been verified on this subscription, and an
# apply must not fail on a missing quota. Enable with openai_judge_enabled.
resource "azurerm_cognitive_deployment" "judge" {
  count                = var.openai_judge_enabled ? 1 : 0
  name                 = "judge"
  cognitive_account_id = azurerm_cognitive_account.openai.id

  model {
    format  = "OpenAI"
    name    = var.openai_judge_model
    version = var.openai_judge_version
  }

  sku {
    name     = var.openai_judge_sku
    capacity = var.openai_judge_capacity
  }

  # The account applies one deployment change at a time.
  depends_on = [azurerm_cognitive_deployment.embeddings]
}
