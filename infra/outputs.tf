output "bucket" {
  value = aws_s3_bucket.results.id
}

output "az" {
  value = { id = var.az_id, name = aws_subnet.this.availability_zone }
}

output "ami_ids" {
  description = "Resolved AMIs. Copy into ami_ids in tfvars to freeze them before the main study."
  value       = local.ami
}

output "hosts" {
  value = {
    for k, i in aws_instance.host : k => {
      id         = i.id
      type       = i.instance_type
      arch       = local.arch[k]
      role       = var.hosts[k].role
      private_ip = i.private_ip
      ssm        = "aws ssm start-session --target ${i.id}"
    }
  }
}
