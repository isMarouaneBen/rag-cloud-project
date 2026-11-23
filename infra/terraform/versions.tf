terraform {
  required_version = ">= 1.9.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Local state is used for the student deployment (gitignored).
  # To move to a shared remote backend later, uncomment and fill:
  # backend "azurerm" {
  #   resource_group_name  = "rg-eki-tfstate"
  #   storage_account_name = "<state-account>"
  #   container_name       = "tfstate"
  #   key                  = "eki.tfstate"
  # }
}

provider "azurerm" {
  features {
    key_vault {
      purge_soft_delete_on_destroy    = true
      recover_soft_deleted_key_vaults = true
    }
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }

  subscription_id = var.subscription_id
}
