# ADR-0023: Public invited Glassbox demo on a single EC2 host

- Status: Accepted
- Date: 2026-10-22
- Supersedes: the private-only ingress decision in ADR-0021

## Context

Glassbox's current Compose runtime needs one host, a local shared home, a
PostgreSQL job queue, and one worker. It has no tenancy model, application
accounts, or OS sandbox for generated training code. Its subprocess watchdogs
and Docker memory limits are operational controls; they do not isolate
arbitrary Python from the worker container or host-mounted application data.

## Decision

Keep the one-host EC2 + Docker Compose topology in `ap-south-2`, with a stable
Elastic IP, encrypted gp3 root/data volumes, SSM administration, private S3
release objects, CloudWatch logs, and a private internal Compose network. Add
Caddy as the only public listener. The EC2 security group accepts only TCP 80
and 443 from the internet; PostgreSQL, FastAPI, the worker, and web container
ports remain host-loopback or Compose-internal only.

When `domain_name` is set, Caddy serves that hostname and manages public ACME
certificates. DNS must point an A record to the Elastic IP before public
ingress is enabled. With no domain configured, Terraform creates no inbound
security-group rules and Compose binds Caddy HTTP to host loopback for SSM port
forwarding only. An EC2 public DNS name or IP does not provide publicly trusted
HTTPS. The Elastic IP keeps a later DNS change stable.

Caddy Basic Auth reads an explicit username allowlist with bcrypt password
hashes from a separately created SSM `SecureString`. Caddy overwrites a
principal header after successful authentication; the API public-demo mode
requires it, checks browser Origin against a second Caddy-overwritten origin
header for every write, applies a per-principal request limit, bounds uploads
to 10 MiB, 10,000 rows and 100 columns, and admits at most one active
background job. Public mutations are deny-by-default. Training,
prediction, reproduction execution, and model-artifact analysis are disabled
in this mode because generated code and pickle loading are not OS-sandboxed.
The API keeps its existing behavior when public-demo mode is off.

Invited users share one Glassbox workspace and can see or change its contents.
The demo is for non-sensitive synthetic data and trusted testers; it is not a
multi-user service. The current training algorithms, local development mode,
and private deployment behavior are not changed.

## Alternatives considered

- **ALB + WAF + multiple instances:** adds recurring charges and operational
  components without making the single-host queue or execution runtime
  multi-host safe.
- **Expose the API directly behind HTTPS:** keeps browser traffic encrypted
  but does not add the missing server-side public-demo policy.
- **Allow invited training with only Basic Auth or cgroups:** rejected because
  neither control is a sandbox for generated Python.
- **Move to ECS/RDS/EFS:** incompatible with the current shared local home and
  outside this cost-conscious Compose deployment.

## Consequences

- Public browser access requires an operator-owned DNS name for trusted HTTPS,
  an A record to the EIP, and an SSM auth-user parameter. These are explicit
  prerequisites; no domain or credentials are invented. Without a domain,
  the endpoint remains accessible only over an SSM-forwarded local port.
- An EIP has an hourly public IPv4 charge. Caddy certificates are persisted on
  encrypted EBS. Losing both the EBS data and its backups loses the certificate
  state and all Glassbox records.
- Training workflows remain available in local/private mode. In the public
  deployment, upload, ingestion, EDA, planning and read-only project workflows
  may be used, but no generated training or model loading is permitted.
- Basic Auth protects the single shared workspace but does not provide
  per-user data ownership. Invite only people trusted to share that workspace.
- API requests are throttled after authentication; failed Basic Auth attempts
  are not edge-rate-limited by this stack.
- Real AWS deployment, certificate issuance, HTTP security headers, proxy
  identity, and end-to-end behavior require a separately approved apply and
  live acceptance run.

## References

- [Caddy Basic Auth](https://caddyserver.com/docs/caddyfile/directives/basic_auth)
- [Caddy automatic HTTPS requirements](https://caddyserver.com/docs/automatic-https)
- [Caddy request body limits](https://caddyserver.com/docs/caddyfile/directives/request_body)
- [Docker Compose service security and resource controls](https://docs.docker.com/reference/compose-file/services/)
