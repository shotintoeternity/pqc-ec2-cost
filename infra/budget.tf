# Alerts at $20/$40/$55 of actual spend. Billing data lags by hours, so expiry (above) is the real control.
resource "aws_budgets_budget" "study" {
  name         = "${var.project}-study"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "cost_filter" {
    for_each = var.budget_scope == "tag" ? [1] : []
    content {
      name   = "TagKeyValue"
      values = ["user:Project$${var.project}"]
    }
  }

  dynamic "notification" {
    for_each = var.budget_alerts_usd
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "ABSOLUTE_VALUE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }
}

resource "aws_ce_cost_allocation_tag" "project" {
  count   = var.activate_cost_tag ? 1 : 0
  tag_key = "Project"
  status  = "Active"
}
