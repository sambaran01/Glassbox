output "instance_id" {
  description = "EC2 instance ID for Session Manager access."
  value       = aws_instance.demo.id
}

output "elastic_ip" {
  description = "Stable origin IPv4; direct access is limited to CloudFront origin-facing addresses and an origin token."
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

output "public_url" {
  description = "CloudFront default HTTPS URL for invited testers."
  value       = "https://${aws_cloudfront_distribution.demo.domain_name}"
}

output "invite_username" {
  value = "glassbox"
}

output "invite_password" {
  description = "Share privately with trusted testers; never paste into logs or screenshots."
  value       = random_password.invite_password.result
  sensitive   = true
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

output "origin_token_parameter_name" {
  description = "SSM SecureString parameter name containing the CloudFront origin token."
  value       = aws_ssm_parameter.origin_token.name
}
