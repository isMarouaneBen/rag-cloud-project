variable "subscription_id" {
  description = "Azure subscription ID. When null, the provider uses ARM_SUBSCRIPTION_ID / the az CLI context."
  type        = string
  default     = null
}

variable "project" {
  description = "Short project prefix used in resource names."
  type        = string
  default     = "eki"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,7}$", var.project))
    error_message = "project must be 2-8 lowercase alphanumeric characters, starting with a letter."
  }
}

variable "environment" {
  description = "Deployment environment tag."
  type        = string
  default     = "dev"
}

variable "location" {
  description = "Azure region. Germany West Central is allowed by the subscription policy and was verified for Azure OpenAI quota."
  type        = string
  default     = "germanywestcentral"
}

variable "owner" {
  description = "Owner tag."
  type        = string
  default     = "student"
}

variable "expires_on" {
  description = "Expiry date tag for the student project."
  type        = string
  default     = "2026-12-06"
}

variable "operator_object_id" {
  description = "Entra ID object id of the human operator. The operator gets Blob contributor, Key Vault secrets officer and OpenAI user roles. Required so a bare apply cannot silently revoke them; Ansible sets it (empty when no signed-in user)."
  type        = string
}

variable "budget_amount_usd" {
  description = "Monthly budget tracked on the resource group, in USD."
  type        = number
  default     = 100
}

variable "budget_start_date" {
  description = "Budget start date (first day of a month, RFC3339)."
  type        = string
  default     = "2026-11-01T00:00:00Z"
}

variable "budget_end_date" {
  description = "Budget end date (RFC3339)."
  type        = string
  default     = "2027-11-01T00:00:00Z"
}

variable "budget_contact_emails" {
  description = "Email addresses notified at 25/50/75/90/100% of the budget. Required so a bare apply cannot silently drop the alerts; Ansible sets it from the signed-in account."
  type        = list(string)
}

variable "openai_chat_model" {
  description = "Azure OpenAI chat model name. gpt-4.1-mini is the chat model with quota in the allowed regions."
  type        = string
  default     = "gpt-4.1-mini"
}

variable "openai_chat_version" {
  description = "Azure OpenAI chat model version."
  type        = string
  default     = "2025-04-14"
}

variable "openai_chat_sku" {
  description = "Azure OpenAI chat deployment SKU. GlobalStandard is the only chat SKU with quota on this subscription."
  type        = string
  default     = "GlobalStandard"
}

variable "openai_chat_capacity" {
  description = "Chat deployment capacity in thousands of tokens per minute."
  type        = number
  default     = 50
}

variable "openai_embedding_model" {
  description = "Azure OpenAI embeddings model name."
  type        = string
  default     = "text-embedding-3-small"
}

variable "openai_embedding_version" {
  description = "Azure OpenAI embeddings model version."
  type        = string
  default     = "1"
}

variable "openai_embedding_sku" {
  description = "Azure OpenAI embeddings deployment SKU. GlobalStandard matches the chat SKU; DataZoneStandard is also available for embeddings in Germany West Central."
  type        = string
  default     = "GlobalStandard"
}

variable "openai_embedding_capacity" {
  description = "Embeddings deployment capacity in thousands of tokens per minute."
  type        = number
  default     = 120
}

variable "openai_judge_enabled" {
  description = "Deploy a separate chat model used only as the RAGAS judge. Check its quota first (00-bootstrap does when Ansible enables it)."
  type        = bool
  default     = false
}

variable "openai_judge_model" {
  description = "RAGAS judge model. It must differ from openai_chat_model, otherwise the generator still grades itself."
  type        = string
  default     = "gpt-4.1"
}

variable "openai_judge_version" {
  description = "RAGAS judge model version."
  type        = string
  default     = "2025-04-14"
}

variable "openai_judge_sku" {
  description = "RAGAS judge deployment SKU."
  type        = string
  default     = "GlobalStandard"
}

variable "openai_judge_capacity" {
  description = "RAGAS judge capacity in thousands of tokens per minute. RAGAS sends ~115k input tokens in a burst of parallel calls: at 30 the judge got 1126 HTTP 429 for 137 successes and failed on 5 answers. Capacity is free on GlobalStandard (billed per token)."
  type        = number
  default     = 150
}

variable "log_retention_days" {
  description = "Log Analytics retention in days."
  type        = number
  default     = 30
}

variable "log_daily_quota_gb" {
  description = "Daily Log Analytics ingestion cap, protecting the student budget."
  type        = number
  default     = 1
}

variable "enable_app_insights" {
  description = "Application Insights for the API (requests + answer events) and its three SLO alerts."
  type        = bool
  default     = true
}

variable "enable_diagnostics" {
  description = "Send audit logs and metrics to Log Analytics."
  type        = bool
  default     = true
}
