locals {
  base_tags = { Project = var.project }
  # Ubuntu's SSM parameter names use amd64/arm64
  arch = { for k, h in var.hosts : k => (contains(data.aws_ec2_instance_type.t[h.type].supported_architectures, "arm64") ? "arm64" : "amd64") }
}

data "aws_ec2_instance_type" "t" {
  for_each      = toset([for h in values(var.hosts) : h.type])
  instance_type = each.value
}

# ---------- network: one public subnet in one AZ, no inbound from the internet, no NAT ----------
resource "aws_vpc" "this" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.project}-vpc" }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
}

resource "aws_subnet" "this" {
  vpc_id                  = aws_vpc.this.id
  cidr_block              = "10.42.1.0/24"
  availability_zone_id    = var.az_id
  map_public_ip_on_launch = true # outbound only (SSM, S3, package and source downloads); budgeted IPv4 hours
  tags                    = { Name = "${var.project}-${var.az_id}" }
}

resource "aws_route_table" "this" {
  vpc_id = aws_vpc.this.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }
}

resource "aws_route_table_association" "this" {
  subnet_id      = aws_subnet.this.id
  route_table_id = aws_route_table.this.id
}

# S3 traffic stays on the AWS network; gateway endpoints are free
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.this.id]
}

# Lock down the VPC's default security group (nothing should use it)
resource "aws_default_security_group" "this" {
  vpc_id = aws_vpc.this.id
}

# ---------- security groups ----------
resource "aws_security_group" "client" {
  name        = "${var.project}-client"
  description = "TLS load generators: no inbound"
  vpc_id      = aws_vpc.this.id
}

resource "aws_security_group" "server" {
  name        = "${var.project}-server"
  description = "Hosts under test: TLS port from the client group only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "server_tls" {
  security_group_id            = aws_security_group.server.id
  referenced_security_group_id = aws_security_group.client.id
  ip_protocol                  = "tcp"
  from_port                    = var.tls_port
  to_port                      = var.tls_port + 1
  description                  = "TLS test traffic from clients: X25519 on tls_port, X25519MLKEM768 on tls_port+1"
}

resource "aws_vpc_security_group_egress_rule" "all" {
  for_each          = { client = aws_security_group.client.id, server = aws_security_group.server.id }
  security_group_id = each.value
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
  description       = "SSM, S3, package mirrors, GitHub; TLS replies"
}
