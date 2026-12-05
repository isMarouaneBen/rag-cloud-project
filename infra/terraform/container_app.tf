# Optional Container Apps backend. The live demo currently runs the same image on the
# lab VM (see infra/ansible/playbooks/40-deploy-backend.yml). Enable this path with
# enable_container_app=true after pushing an image to ACR and creating the Key Vault secrets.
variable "enable_container_app" {
  description = "Create the Container Apps backend instead of (or in addition to) the VM deployment."
  type        = bool
  default     = false
}

variable "container_app_image" {
  description = "Full image reference, e.g. <acr>.azurecr.io/eki-backend:<immutable-tag>."
  type        = string
  default     = ""
}

# Secrets never pass through Terraform: values sent as variables would be stored in plain text
# in the state (`sensitive` only hides them from the plan output). The Container App reads them
# from Key Vault with its identity (`id-eki-api` holds Key Vault Secrets User, security.tf).
# Set them once, out of band, before enable_container_app=true:
#   az keyvault secret set --vault-name <key_vault_name> --name eki-jwt-secret --value <32+ chars>
#   az keyvault secret set --vault-name <key_vault_name> --name eki-demo-password-it --value ...
#   (same for eki-demo-password-rh and eki-demo-password-admin)
locals {
  container_app_secrets = {
    "jwt-secret"          = "eki-jwt-secret"
    "demo-password-it"    = "eki-demo-password-it"
    "demo-password-rh"    = "eki-demo-password-rh"
    "demo-password-admin" = "eki-demo-password-admin"
  }
}

resource "azurerm_container_app" "backend" {
  count = var.enable_container_app ? 1 : 0

  name                         = "eki-backend"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.api.id]
  }

  registry {
    server   = azurerm_container_registry.main.login_server
    identity = azurerm_user_assigned_identity.api.id
  }

  template {
    min_replicas = 0
    max_replicas = 1

    container {
      name   = "eki-backend"
      image  = var.container_app_image
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "EKI_ENV"
        value = "prod"
      }
      env {
        name  = "EKI_CONFIG"
        value = "evaluation/configs/A.yaml"
      }
      env {
        name  = "EKI_INDEX_DIR"
        value = "/app/data/index/current"
      }
      env {
        name  = "EKI_LLM_MODEL"
        value = "azure:chat"
      }
      env {
        name  = "EKI_EMBEDDING_MODEL"
        value = "azure:embeddings"
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.api.client_id
      }
      env {
        name  = "AZURE_OPENAI_ENDPOINT"
        value = azurerm_cognitive_account.openai.endpoint
      }
      env {
        name  = "OPENAI_API_VERSION"
        value = "2024-10-21"
      }
      env {
        name        = "EKI_JWT_SECRET"
        secret_name = "jwt-secret"
      }
      env {
        name        = "EKI_DEMO_PASSWORD_IT"
        secret_name = "demo-password-it"
      }
      env {
        name        = "EKI_DEMO_PASSWORD_RH"
        secret_name = "demo-password-rh"
      }
      env {
        name        = "EKI_DEMO_PASSWORD_ADMIN"
        secret_name = "demo-password-admin"
      }
    }
  }

  ingress {
    external_enabled = true
    target_port      = 8000

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  # Versionless references: they follow the latest version of each Key Vault secret.
  dynamic "secret" {
    for_each = local.container_app_secrets
    content {
      name                = secret.key
      key_vault_secret_id = "${azurerm_key_vault.main.vault_uri}secrets/${secret.value}"
      identity            = azurerm_user_assigned_identity.api.id
    }
  }

  lifecycle {
    precondition {
      condition     = var.container_app_image != ""
      error_message = "Set container_app_image, and create the Key Vault secrets listed above."
    }
  }

  tags = local.tags
}
