data "archive_file" "expiry" {
  type        = "zip"
  source_file = "${path.module}/expiry/handler.py"
  output_path = "${path.module}/.build/expiry.zip"
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "expiry" {
  name               = "${var.project}-expiry"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_cloudwatch_log_group" "expiry" {
  name              = "/aws/lambda/${var.project}-expiry"
  retention_in_days = 14
}

data "aws_iam_policy_document" "expiry" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.expiry.arn}:*"]
  }
  statement {
    sid       = "Describe"
    actions   = ["ec2:DescribeInstances", "ec2:DescribeVolumes"]
    resources = ["*"]
  }
  statement {
    sid       = "ActOnProjectResourcesOnly"
    actions   = ["ec2:TerminateInstances", "ec2:DeleteVolume"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Project"
      values   = [var.project]
    }
  }
}

resource "aws_iam_role_policy" "expiry" {
  name   = "expiry"
  role   = aws_iam_role.expiry.id
  policy = data.aws_iam_policy_document.expiry.json
}

resource "aws_lambda_function" "expiry" {
  function_name    = "${var.project}-expiry"
  role             = aws_iam_role.expiry.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.expiry.output_path
  source_code_hash = data.archive_file.expiry.output_base64sha256
  timeout          = 60
  memory_size      = 128
  environment {
    variables = {
      PROJECT           = var.project
      DEFAULT_MAX_HOURS = "6"
      GRACE_HOURS       = "0.25"
    }
  }
  depends_on = [aws_cloudwatch_log_group.expiry, aws_iam_role_policy.expiry]
}

resource "aws_cloudwatch_event_rule" "expiry" {
  name                = "${var.project}-expiry"
  schedule_expression = "rate(10 minutes)"
}

resource "aws_cloudwatch_event_target" "expiry" {
  rule = aws_cloudwatch_event_rule.expiry.name
  arn  = aws_lambda_function.expiry.arn
}

resource "aws_lambda_permission" "expiry" {
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.expiry.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.expiry.arn
}
