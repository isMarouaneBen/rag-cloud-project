# Optional Container Apps backend. The live demo currently runs the same image on the
# lab VM (see infra/ansible/playbooks/40-deploy-backend.yml). Enable this path with
# enable_container_app=true after pushing an image to ACR and setting the secrets.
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

variable "container_app_jwt_secret" {
  description = "HS256 key for the Container App (sensitive; prefer a Key Vault reference in production)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "container_app_demo_password_it" {
  type      = string
  default   = ""
  sensitive = true
}

variable "container_app_demo_password_rh" {
  type      = string
  default   = ""
  sensitive = true
}

variable "container_app_demo_password_admin" {
  type      = string
  default   = ""
  sensitive = true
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
        value = "evaluation/configs/production.yaml"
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

  secret {
    name  = "jwt-secret"
    value = var.container_app_jwt_secret
  }
  secret {
    name  = "demo-password-it"
    value = var.container_app_demo_password_it
  }
  secret {
    name  = "demo-password-rh"
    value = var.container_app_demo_password_rh
  }
  secret {
    name  = "demo-password-admin"
    value = var.container_app_demo_password_admin
  }

  lifecycle {
    precondition {
      condition     = var.container_app_image != "" && length(var.container_app_jwt_secret) >= 32
      error_message = "Set container_app_image and a container_app_jwt_secret of at least 32 characters."
    }
  }

  tags = local.tags
}
