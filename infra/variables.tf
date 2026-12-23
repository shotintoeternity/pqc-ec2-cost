variable "region" {
  type    = string
  default = "us-east-1"
}

variable "az_id" {
  description = "Availability Zone ID (stable across accounts). Protocol v1.1 D4: use1-az4, fallback use1-az6."
  type        = string
  default     = "use1-az4"
}

variable "project" {
  description = "Value of the Project tag on every resource; budget and expiry job key on it."
  type        = string
  default     = "pqc-ec2"
}

variable "cohort" {
  description = "Cohort label for this launch, e.g. pilot, c1..c5. Tagged on instances and used in run IDs."
  type        = string
  default     = "none"
}

variable "hosts" {
  description = <<-EOT
    Instances to run now, keyed by short name. Empty map = no instances (the state between cohorts).
    role: server (TLS port open to clients), client (load generator), pilot (both), build.
    max_hours: the OS schedules a shutdown after this long (instance-initiated shutdown terminates), and the
    expiry Lambda terminates anything older than this, independently of the host.
  EOT
  type = map(object({
    type      = string
    role      = string
    max_hours = optional(number, 5)
  }))
  default = {}
  validation {
    condition     = alltrue([for h in values(var.hosts) : contains(["server", "client", "pilot", "build"], h.role)])
    error_message = "role must be server, client, pilot or build."
  }
  validation {
    condition     = alltrue([for h in values(var.hosts) : h.max_hours > 0 && h.max_hours <= 12])
    error_message = "max_hours must be in (0, 12]."
  }
}

variable "ami_ids" {
  description = "Pinned AMI IDs by architecture. Leave null during the pilot to resolve Canonical's current Ubuntu 24.04; freeze the resolved IDs (output ami_ids) here before the main study."
  type        = object({ amd64 = optional(string), arm64 = optional(string) })
  default     = {}
}

variable "spot" {
  description = "Launch hosts as one-time Spot instances (protocol v1.1 item 21). Costs in the analysis still use On-Demand prices."
  type        = bool
  default     = false
}

variable "root_volume_gb" {
  type    = number
  default = 20
}

variable "tls_port" {
  type    = number
  default = 4433
}

variable "code_tarball" {
  description = "Study code archive uploaded to S3 for hosts to fetch (made by infra/package.sh)."
  type        = string
  default     = "../out/study.tar.gz"
}

variable "budget_email" {
  description = "Address for budget alerts. Set it in a gitignored *.tfvars file, never in committed code."
  type        = string
}

variable "budget_limit_usd" {
  type    = number
  default = 60
}

variable "budget_alerts_usd" {
  type    = list(number)
  default = [20, 40, 55]
}

variable "budget_scope" {
  description = "tag: only resources tagged Project=<project> (needs the cost allocation tag activated). account: the whole account."
  type        = string
  default     = "tag"
  validation {
    condition     = contains(["tag", "account"], var.budget_scope)
    error_message = "budget_scope must be tag or account."
  }
}

variable "activate_cost_tag" {
  description = "Activate Project as a cost allocation tag. Fails until AWS billing has seen the tag once (up to 24 h after first tagged resource); enable on a later apply."
  type        = bool
  default     = false
}

variable "results_retention_days" {
  description = "Protocol: expire raw cloud artifacts after 30 days once archived locally."
  type        = number
  default     = 30
}
