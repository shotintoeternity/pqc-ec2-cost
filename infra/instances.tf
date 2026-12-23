data "aws_ssm_parameter" "ubuntu" {
  for_each = toset(["amd64", "arm64"])
  name     = "/aws/service/canonical/ubuntu/server/24.04/stable/current/${each.key}/hvm/ebs-gp3/ami-id"
}

locals {
  ami = {
    amd64 = coalesce(var.ami_ids.amd64, nonsensitive(data.aws_ssm_parameter.ubuntu["amd64"].value))
    arm64 = coalesce(var.ami_ids.arm64, nonsensitive(data.aws_ssm_parameter.ubuntu["arm64"].value))
  }
  sgs = {
    server = [aws_security_group.server.id]
    client = [aws_security_group.client.id]
    pilot  = [aws_security_group.server.id, aws_security_group.client.id]
    build  = [aws_security_group.client.id] # no inbound
  }
}

resource "aws_instance" "host" {
  for_each = var.hosts

  ami                    = local.ami[local.arch[each.key]]
  instance_type          = each.value.type
  subnet_id              = aws_subnet.this.id
  vpc_security_group_ids = local.sgs[each.value.role]
  iam_instance_profile   = aws_iam_instance_profile.host.name
  # One-time Spot instances always terminate on OS shutdown, and AWS rejects setting the attribute for them.
  instance_initiated_shutdown_behavior = var.spot ? null : "terminate"
  monitoring                           = false

  # Protocol v1.1 item 21: main-study cohorts run on one-time Spot (same hardware, lower price); results are still
  # costed at On-Demand prices from prices.json. No max price: the cap is the On-Demand price.
  dynamic "instance_market_options" {
    for_each = var.spot ? [1] : []
    content {
      market_type = "spot"
      spot_options {
        spot_instance_type             = "one-time"
        instance_interruption_behavior = "terminate"
      }
    }
  }
  # no key pair: access is through SSM Session Manager only

  metadata_options {
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 1
    http_endpoint               = "enabled"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gb
    encrypted             = true
    delete_on_termination = true
    tags                  = merge(local.base_tags, { Name = "pqc-${var.cohort}-${each.key}", Cohort = var.cohort })
  }

  user_data = templatefile("${path.module}/userdata.sh.tftpl", {
    project     = var.project
    name        = each.key
    role        = each.value.role
    cohort      = var.cohort
    bucket      = aws_s3_bucket.results.id
    tls_port    = var.tls_port
    max_minutes = ceil(each.value.max_hours * 60)
  })
  user_data_replace_on_change = true

  tags = {
    Name              = "pqc-${var.cohort}-${each.key}"
    Cohort            = var.cohort
    Role              = each.value.role
    ExpiresAfterHours = tostring(each.value.max_hours)
    Market            = var.spot ? "spot" : "on-demand"
  }

  depends_on = [aws_s3_object.code, aws_iam_role_policy.host_s3, aws_iam_role_policy_attachment.ssm, aws_route_table_association.this]
}
