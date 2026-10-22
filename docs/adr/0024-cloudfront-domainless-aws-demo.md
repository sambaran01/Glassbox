# ADR 0024: CloudFront hostname for the invited AWS demo

Status: Accepted, supersedes the Caddy/custom-domain edge in ADR 0023.

## Context

The owner has no domain and wants a browser-accessible portfolio demo on the existing EC2 and Docker Compose stack. The API has a shared workspace and its worker executes generated training code with database credentials and shared storage.

## Decision

Use the default CloudFront HTTPS hostname. A viewer-request CloudFront Function gates every request with a Terraform-generated high-entropy Basic credential and strips Authorization before origin forwarding. CloudFront adds a separate origin token. A public EC2 origin allows low-cost host egress without NAT; its security group admits port 8080 only from AWS's CloudFront origin-facing managed prefix list, and NGINX verifies the token before serving frontend or API routes. The existing public-demo API restrictions remain enabled. Terraform manages the edge, network, host, encrypted data volume, private release archive, IAM, logs, and origin token. The external PostgreSQL password remains outside Terraform.

## Consequences

CloudFront to EC2 uses HTTP because a trusted origin certificate cannot be issued for an AWS-generated EC2 hostname without owning a domain. The demo has viewer HTTPS but not end-to-end TLS. It must not host confidential data. The Terraform state contains the invite and origin tokens and requires encrypted storage and backup. The public workspace is shared and generated-code training remains unavailable; local/private Glassbox retains the full workflow. Future work may introduce a domain, an end-to-end TLS origin, a hardened job sandbox, and per-user ownership if the portfolio scope grows.

The first live bootstrap showed that Docker does not publish the API's loopback host port while it is attached only to internal networks. The API therefore also joins the edge bridge to satisfy the existing host readiness check; its host binding remains `127.0.0.1:8000` and the EC2 security group admits only CloudFront-to-NGINX traffic on 8080. The worker and PostgreSQL remain on internal networks. This gives the API network egress allowed by the host security group, so API input handling remains a security boundary.
