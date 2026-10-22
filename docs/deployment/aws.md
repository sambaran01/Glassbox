# AWS deployment runbook

The maintained deployment instructions, architecture diagram, cost estimate, security limits, backups, diagnostics, and exact Terraform commands are in the [AWS Terraform README](../../infra/terraform/aws/README.md).

This is an invited, shared-workspace demonstration over CloudFront's default HTTPS hostname. CloudFront uses HTTP to the EC2 origin. Public training and other generated-code workflows remain disabled until a separate, tested execution isolation boundary exists. Do not describe this deployment as multi-tenant or end-to-end TLS.
