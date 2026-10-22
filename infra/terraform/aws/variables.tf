variable "aws_region" {
  description = "AWS region for the single-AZ demonstration."
  type        = string
  default     = "ap-south-2"
}

variable "name_prefix" {
  description = "Short resource-name prefix; also contributes to the globally unique release bucket name."
  type        = string
  default     = "glassbox-demo"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}$", var.name_prefix))
    error_message = "name_prefix must be 3-21 lowercase letters, digits, or hyphens and start with a letter."
  }
}

variable "availability_zone" {
  description = "Single-AZ placement for the Hyderabad demonstration. Select an available AZ in the selected account and region."
  type        = string
  default     = "ap-south-2a"
}

variable "domain_name" {
  description = "Optional DNS hostname for public HTTPS. When blank, Caddy binds to host loopback only and is reachable through an SSM port forward. Set an A record to the allocated Elastic IP before enabling public HTTPS."
  type        = string
  default     = ""

  validation {
    condition = var.domain_name == "" || (
      length(var.domain_name) <= 253 &&
      alltrue([
        for label in split(".", var.domain_name) :
        length(label) >= 1 &&
        length(label) <= 63 &&
        can(regex("^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?$", label))
      ])
    )
    error_message = "domain_name must be empty or a DNS hostname without a scheme, path, or trailing dot."
  }
}

variable "instance_type" {
  description = "Single-host Compose instance. t3.large provides 2 x86_64 vCPU and 8 GiB RAM in ap-south-2; size up only after measuring the actual workload."
  type        = string
  default     = "t3.large"
}

variable "ami_id" {
  description = "Optional pinned Ubuntu 24.04 AMI ID. If null, resolve Canonical's current stable amd64 EBS gp3 image in this region. Set the resolved ID in tfvars for repeatable rebuilds."
  type        = string
  default     = null
  nullable    = true

  validation {
    condition     = var.ami_id == null || can(regex("^ami-[0-9a-f]+$", var.ami_id))
    error_message = "ami_id must be null or an AMI ID such as ami-0123456789abcdef0."
  }
}

variable "root_volume_size_gib" {
  description = "Encrypted gp3 root disk for Ubuntu, Docker, and disposable image layers."
  type        = number
  default     = 30

  validation {
    condition     = var.root_volume_size_gib >= 20 && var.root_volume_size_gib <= 1000
    error_message = "root_volume_size_gib must be between 20 and 1000."
  }
}

variable "data_volume_size_gib" {
  description = "Encrypted gp3 data disk for PostgreSQL, datasets, jobs, generated scripts, and model artifacts. It is independent of EC2 termination."
  type        = number
  default     = 100

  validation {
    condition     = var.data_volume_size_gib >= 20 && var.data_volume_size_gib <= 16000
    error_message = "data_volume_size_gib must be between 20 and 16000."
  }
}

variable "app_release_ref" {
  description = "Immutable 40-character Git commit SHA represented by app_release_archive and deployed from private S3."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.app_release_ref))
    error_message = "app_release_ref must be a full lowercase 40-character Git commit SHA."
  }
}

variable "app_release_archive" {
  description = "ZIP archive created by scripts/package-release.ps1, relative to this Terraform root unless absolute."
  type        = string
  default     = ".build/glassbox-source.zip"
}

variable "db_password_parameter_name" {
  description = "Name of a pre-created SSM SecureString using the AWS-managed aws/ssm key. The password is not read into Terraform."
  type        = string
  default     = "/glassbox-demo/postgres-password"

  validation {
    condition     = can(regex("^/[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$", var.db_password_parameter_name))
    error_message = "db_password_parameter_name must be an absolute SSM parameter name."
  }
}

variable "demo_auth_parameter_name" {
  description = "Pre-created SSM SecureString containing up to ten Caddy Basic Auth usernames and bcrypt hashes. Terraform never reads its value."
  type        = string
  default     = "/glassbox-demo/caddy-users"

  validation {
    condition     = can(regex("^/[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*$", var.demo_auth_parameter_name))
    error_message = "demo_auth_parameter_name must be an absolute SSM parameter name."
  }
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for container stdout/stderr."
  type        = number
  default     = 14

  validation {
    condition     = contains([1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365], var.log_retention_days)
    error_message = "Choose a supported CloudWatch Logs retention value."
  }
}
