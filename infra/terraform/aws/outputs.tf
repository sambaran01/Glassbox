output "instance_id" {
  description = "EC2 instance ID for Session Manager access."
  value       = aws_instance.demo.id
}

output "elastic_ip" {
  description = "Stable public IPv4 for the optional DNS A record. Ingress is closed until domain_name is set."
  value       = aws_eip.demo.public_ip
}

output "ami_id" {
  description = "Resolved Ubuntu AMI. Record this value in tfvars to pin future rebuilds."
  value       = nonsensitive(local.ubuntu_ami_id)
}

output "release_bucket" {
  description = "Private S3 bucket for the pinned app archive and reviewed deployment overlay."
  value       = aws_s3_bucket.release.bucket
}

output "persistent_volume_id" {
  description = "Encrypted gp3 volume holding the existing Compose PostgreSQL and Glassbox home volumes."
  value       = aws_ebs_volume.data.id
}

output "application_access" {
  description = "Public HTTPS when domain_name is configured; otherwise use the SSM-only local HTTP tunnel."
  value       = var.domain_name != "" ? "https://${var.domain_name}" : "http://127.0.0.1:18080 (SSM port forward required)"
}

output "release_parameter_name" {
  description = "SSM String parameter with the current source commit."
  value       = aws_ssm_parameter.app_release_ref.name
}

output "compose_overlay_parameter_name" {
  description = "SSM String parameter with the SHA-256 of the reviewed Compose overlay."
  value       = aws_ssm_parameter.compose_overlay_ref.name
}

output "db_password_parameter_name" {
  description = "SSM SecureString parameter name; its value is never output by Terraform."
  value       = var.db_password_parameter_name
}

output "demo_auth_parameter_name" {
  description = "SSM SecureString parameter name containing the Caddy invite allowlist; its value is never output by Terraform."
  value       = var.demo_auth_parameter_name
}
