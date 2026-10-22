output "instance_id" {
  description = "EC2 instance ID for Session Manager access."
  value       = aws_instance.demo.id
}

output "instance_public_ip" {
  description = "Egress-only public IPv4 address; the security group has no ingress rules."
  value       = aws_instance.demo.public_ip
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

output "web_tunnel_url" {
  description = "Open after starting an SSM port-forward session to local port 4173."
  value       = "http://127.0.0.1:4173"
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
