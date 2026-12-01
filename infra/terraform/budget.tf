# Budget guardrails requested by the cahier des charges (§J1/J12):
# 25 / 50 / 75 / 90 / 100 USD alerts on the project resource group.
resource "azurerm_consumption_budget_resource_group" "main" {
  name              = local.budget_name
  resource_group_id = azurerm_resource_group.main.id
  amount            = var.budget_amount_usd
  time_grain        = "Monthly"

  time_period {
    start_date = var.budget_start_date
    end_date   = var.budget_end_date
  }

  dynamic "notification" {
    for_each = length(var.budget_contact_emails) > 0 ? [25, 50, 75, 90, 100] : [100]

    content {
      enabled        = true
      threshold      = notification.value
      operator       = "GreaterThanOrEqualTo"
      threshold_type = "Actual"
      contact_emails = var.budget_contact_emails
    }
  }
}
