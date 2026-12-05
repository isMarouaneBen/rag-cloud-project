# Application monitoring (review step 5): request telemetry and one "answer" event per query,
# exported by the API itself (eki/api/telemetry.py) into the existing Log Analytics workspace,
# plus three alerts tied to the SLOs in docs/RUNBOOK.md. The workspace daily cap still applies.
#
# Ingestion is Entra ID only (local authentication off): the connection string is not a
# credential, the API managed identity writes with Monitoring Metrics Publisher.

resource "azurerm_application_insights" "main" {
  count = var.enable_app_insights ? 1 : 0

  name                         = local.app_insights_name
  resource_group_name          = azurerm_resource_group.main.name
  location                     = azurerm_resource_group.main.location
  workspace_id                 = azurerm_log_analytics_workspace.main.id
  application_type             = "web"
  local_authentication_enabled = false
  tags                         = local.tags
}

resource "azurerm_role_assignment" "api_app_insights_publisher" {
  count = var.enable_app_insights ? 1 : 0

  scope                = azurerm_application_insights.main[0].id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_user_assigned_identity.api.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_monitor_action_group" "ops" {
  count = var.enable_app_insights ? 1 : 0

  name                = local.action_group_name
  resource_group_name = azurerm_resource_group.main.name
  short_name          = "eki-ops"
  tags                = local.tags

  dynamic "email_receiver" {
    for_each = var.budget_contact_emails
    content {
      name                    = "ops-${email_receiver.key}"
      email_address           = email_receiver.value
      use_common_alert_schema = true
    }
  }
}

locals {
  # Thresholds mirror the SLOs (docs/RUNBOOK.md). Each alert reads Application Insights tables.
  api_alerts = {
    server-errors = {
      description = "More than 5 HTTP 5xx answers in 15 minutes (availability SLO)."
      severity    = 1
      frequency   = "PT5M"
      window      = "PT15M"
      query       = "requests | where toint(resultCode) >= 500"
      aggregation = "Count"
      column      = null
      threshold   = 5
    }
    query-latency-p95 = {
      description = "p95 latency of POST /api/query above 15 s over 15 minutes (latency SLO)."
      severity    = 2
      frequency   = "PT5M"
      window      = "PT15M"
      query       = <<-KQL
        requests
        | where name has "/api/query"
        | summarize p95_ms = percentile(duration, 95), n = count()
        | where n >= 5
      KQL
      aggregation = "Maximum"
      column      = "p95_ms"
      threshold   = 15000
    }
    abstention-rate = {
      description = "More than 60% abstentions over the last hour (at least 10 answers): retrieval or model regression."
      severity    = 2
      frequency   = "PT15M"
      window      = "PT1H"
      query       = <<-KQL
        traces
        | where message == "answer"
        | extend abstained = tostring(customDimensions.abstained) =~ "true"
        | summarize rate = avg(iff(abstained, 1.0, 0.0)), n = count()
        | where n >= 10
      KQL
      aggregation = "Maximum"
      column      = "rate"
      threshold   = 0.6
    }
  }
}

resource "azurerm_monitor_scheduled_query_rules_alert_v2" "api" {
  for_each = var.enable_app_insights ? local.api_alerts : {}

  name                    = "alert-${var.project}-${each.key}"
  resource_group_name     = azurerm_resource_group.main.name
  location                = azurerm_resource_group.main.location
  description             = each.value.description
  severity                = each.value.severity
  evaluation_frequency    = each.value.frequency
  window_duration         = each.value.window
  scopes                  = [azurerm_application_insights.main[0].id]
  auto_mitigation_enabled = true
  tags                    = local.tags

  criteria {
    query                   = each.value.query
    time_aggregation_method = each.value.aggregation
    metric_measure_column   = each.value.column
    operator                = "GreaterThan"
    threshold               = each.value.threshold

    failing_periods {
      minimum_failing_periods_to_trigger_alert = 1
      number_of_evaluation_periods             = 1
    }
  }

  action {
    action_groups = [azurerm_monitor_action_group.ops[0].id]
  }
}
