# Glassbox on AWS EC2 with Docker Compose

This guide describes the restricted, invite-only Glassbox web demonstration in
`ap-south-2`. It preserves the current single-host application contract:
PostgreSQL is the durable queue/metadata database, the worker shares the
Glassbox home volume with the API, and datasets, jobs, scripts, and artifacts
use the existing filesystem storage. Terraform creates no AWS resources during
format, init, validate, or CI checks. A human must separately approve each
`terraform apply`.

## Architecture

```mermaid
flowchart TD
  Browser[Invited tester browser]
  DNS[Operator DNS A record]
  EIP[Elastic IP]
  SG[Security group<br/>80/443 TCP only when domain is set]
  subgraph VPC[Single-AZ VPC in ap-south-2]
    Caddy[Caddy reverse proxy<br/>Basic Auth, HTTPS, headers, 11 MiB body cap]
    Web[React static frontend<br/>internal Compose network]
    API[FastAPI<br/>invite identity + origin check + API throttle]
    PG[(PostgreSQL 16<br/>durable queue and metadata)]
    Worker[One ML worker<br/>2 GiB job budget, 1 thread, 30 min]
    EBS[(Encrypted gp3 EBS<br/>PostgreSQL, Glassbox home, Caddy certificates)]
    CW[CloudWatch Logs<br/>14-day retention]
    Role[EC2 IAM role<br/>SSM, exact S3/SSM/Logs access]
    SSM[SSM Parameter Store<br/>DB password + Caddy invite hashes]
    S3[Private encrypted S3<br/>immutable source + Compose release]
  end
  Browser --> DNS --> EIP --> SG --> Caddy
  Caddy --> Web
  Caddy --> API
  API --> PG
  Worker --> PG
  PG --> EBS
  API --> EBS
  Worker --> EBS
  Caddy --> EBS
  Role --> SSM
  Role --> S3
  Role --> CW
  Admin[Operator] -->|Session Manager| VPC
  SSM --> Role
  S3 --> Role
```

One Ubuntu 24.04 x86_64 `t3.large` runs the existing Compose project. It has
2 vCPU and 8 GiB RAM. A stable Elastic IP is used for host egress and later DNS.
There is no NAT Gateway, ALB, RDS, ECS, EKS, or customer-managed KMS key. The
S3 gateway endpoint has no hourly endpoint charge. An operator uses Session
Manager; SSH is not configured.

Only Caddy publishes browser ports. When `domain_name` is empty, Terraform
creates **no inbound security-group rules** and Caddy binds host port 80 to
`127.0.0.1`; use an encrypted SSM port-forward for local HTTP. When a domain is
configured, Terraform opens TCP 80 and 443 to the internet and Caddy obtains
and renews a trusted certificate. Caddy redirects HTTP to HTTPS. DNS must point
an A record to the Elastic IP; remove stale AAAA records because this stack
does not provision IPv6. Terraform does not create or invent a domain. The
Elastic IP costs money even in loopback-only mode.

PostgreSQL, API, worker, and web ports are either Compose-internal or bound to
host loopback for administrative/smoke checks. PostgreSQL, the worker, and
FastAPI are not direct public listeners. The worker has its own internal
network with PostgreSQL; it cannot directly reach the API, Caddy, or internet.
Caddy reaches only the API and web network segments. Application containers
run as non-root except the one-shot volume ownership initializer, drop Linux
capabilities, use `no-new-privileges`, have cgroup memory/CPU/PID limits, and
do not mount the Docker socket.

## Public demonstration policy

Glassbox currently has no application-level user accounts, workspace tenancy,
or hardened OS sandbox for generated training code. The public deployment is
therefore for **trusted invited testers using synthetic, non-sensitive data**.
All invites share one Glassbox workspace and can see or change its projects,
uploads, jobs, and reports.

Caddy enforces an explicit Basic Auth allowlist containing at most ten
usernames and bcrypt hashes held in an SSM `SecureString`. Caddy overwrites the
identity and expected-origin headers sent to FastAPI after authentication.
Public API writes require that proxy identity, a same-origin browser request,
and an endpoint on the small public write allowlist. The API limits each
authenticated invite to 120 API requests/minute, at most one active background
job, CSV/Parquet files only, 10 MiB per upload, 10,000 rows, 100 columns, EDA
budget of 2 GiB/one thread/30 minutes, and a worker container capped at 3 GiB.
The API container is capped at 768 MiB; PostgreSQL at 1 GiB; web and Caddy at
256 MiB each. Ingest/EDA/planning use the existing Glassbox resource admission
and durable PostgreSQL queue.

Model training, generated-script verification/reproduction, prediction,
Failure Lab/model comparison/improvement-advice submissions, and other
unapproved API mutations are rejected in public mode. These workflows can
execute generated Python or load pickle/joblib artifacts, and Docker resource
limits, a login gate, and an allowlist are not a sandbox. Public mode does not
make those workflows safe. Local/private development mode remains unchanged.

The API request throttle applies after a valid invite has authenticated; Caddy
Basic Auth failures themselves do not have an edge rate limiter or WAF. Use
long unique passwords, keep the invite list small, and revoke credentials
promptly. No sensitive data or third-party data belongs in this demo. A proper
OS-level training sandbox and application tenancy are prerequisites for
enabling public training or untrusted users.

## Prerequisites and environment configuration

Required operator tools:

- Terraform 1.16.5 (Terraform 1.8+ and <2.0 are accepted by the root config).
- AWS CLI v2 authenticated to account `876982715945`, region `ap-south-2`.
- Docker Desktop/Engine with Compose v2, Git, and PowerShell 7.
- AWS Session Manager plugin.
- A private repository checkout and an encrypted local location for Terraform
  state backups and saved plans.
- For public HTTPS: an operator-owned domain and ability to add an A record.

Confirm identity without printing credentials:

```powershell
$region = "ap-south-2"
$expectedAccountId = "876982715945"
$account = (aws sts get-caller-identity --region $region --query Account --output text).Trim()
if ($account -ne $expectedAccountId) { throw "Wrong AWS account; stop." }
terraform version
aws --version
docker version
docker compose version
session-manager-plugin --version
```

Two external secrets are required before the host starts:

1. Existing PostgreSQL password: `/glassbox-demo/postgres-password`. It is a
   separately managed SSM SecureString encrypted with `alias/aws/ssm`; reuse
   it. Do not retrieve it or let Terraform manage it.
2. Caddy invite allowlist: `/glassbox-demo/caddy-users`. Create it once, or
   explicitly rotate it, using the helper below. The helper prompts for each
   password as a SecureString, passes it to the pinned Caddy hash command on
   stdin, writes only bcrypt hashes to an ACL-restricted temporary JSON file,
   and uses `Overwrite=false` unless `-ReplaceExisting` is explicitly given.
   It checks account and parameter metadata without reading an existing
   value. Terraform never reads the allowlist value.

```powershell
.\scripts\create-aws-demo-auth.ps1 -Region $region -ExpectedAccountId $expectedAccountId
# To replace the complete allowlist after confirmation:
.\scripts\create-aws-demo-auth.ps1 -Region $region -ExpectedAccountId $expectedAccountId -ReplaceExisting
```

The SSM values are not placed in Terraform variables, Terraform state, GitHub
secrets, build arguments, source ZIPs, frontend code, or command-line options.
At runtime, the EC2 role retrieves them; the database password is held in a
mode-0600 `/run` environment file on tmpfs and in container environment
configuration. The invite hash file is mode 0440 on tmpfs and readable only by
Caddy's dedicated UID/GID. Root on the EC2 host can still inspect runtime
container settings and data.

Terraform variables are in `infra/terraform/aws/variables.tf`. Set only these
in the ignored `infra/terraform/aws/terraform.tfvars`:

| Variable | Default | Purpose |
|---|---|---|
| `aws_region` | `ap-south-2` | Single deployment region |
| `availability_zone` | `ap-south-2a` | Instance and EBS placement |
| `instance_type` | `t3.large` | 2 vCPU / 8 GiB x86_64 host |
| `root_volume_size_gib` | 30 | OS and disposable Docker image layers |
| `data_volume_size_gib` | 100 | Durable PostgreSQL, uploads, jobs, app home, and Caddy data |
| `ami_id` | verified Ubuntu 24.04 amd64 AMI | Pin the account/region-specific Canonical image |
| `app_release_ref` | required | Exact 40-character Git commit packaged below |
| `app_release_archive` | `.build/glassbox-source.zip` | Immutable packaged application release |
| `domain_name` | empty | Empty means SSM-only loopback; hostname enables public HTTPS/ingress |
| `db_password_parameter_name` | `/glassbox-demo/postgres-password` | Name only; the value stays in SSM |
| `demo_auth_parameter_name` | `/glassbox-demo/caddy-users` | Name only; the value stays in SSM |
| `log_retention_days` | 14 | CloudWatch container log retention |

The example uses the known Hyderabad Canonical Ubuntu 24.04 x86_64 AMI
`ami-08ba72c10f98c925f` and AZ `ap-south-2a`; recheck both in the target
account before provisioning.

## Immutable release packaging and local validation

Package the exact commit you intend to deploy. `scripts/package-release.ps1`
creates a ZIP archive using `git archive`, embeds its commit marker, extracts
`compose.aws.yaml` from that same commit, and writes a matching local marker.
Terraform refuses a plan/apply if the marker does not match `app_release_ref`.
The overlay object is content-addressed by release SHA and SHA-256. Caddy
configuration files are in the source archive for that same commit.

```powershell
git status --short
git rev-parse HEAD
.\scripts\package-release.ps1 -Commit HEAD
# Set app_release_ref to the exact SHA printed by the package script.
Copy-Item infra/terraform/aws/terraform.tfvars.example infra/terraform/aws/terraform.tfvars
```

After editing the ignored tfvars file, run static checks and inspect the
combined Compose configuration. The Caddy check uses the pinned Caddy image
and an artificial validation-only bcrypt hash:

```powershell
terraform -chdir=infra/terraform/aws fmt -check -recursive
terraform -chdir=infra/terraform/aws init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/terraform/aws validate
$env:AWS_REGION = "ap-south-2"
$env:GLASSBOX_LOG_GROUP = "/glassbox-demo"
$env:GLASSBOX_CADDY_BIND_ADDRESS = "127.0.0.1"
$root = (Resolve-Path .).Path
$env:GLASSBOX_CADDYFILE_PATH = Join-Path $root "infra/terraform/aws/Caddyfile.local"
$env:GLASSBOX_SITE_CONFIG_PATH = Join-Path $root "infra/terraform/aws/glassbox-site.caddy"
$env:GLASSBOX_CADDY_USERS_PATH = Join-Path $root "infra/terraform/aws/glassbox-site.caddy"
docker compose --profile web `
  -f compose.yaml -f infra/terraform/aws/compose.aws.yaml config --quiet
```

CI also scans Terraform with Checkov, parses shell/PowerShell scripts, tests the
public API policy, and validates both Caddy configurations. These checks are
not a deployment or a live security assessment.

## Deployment procedure

Deployment has two stages so a real DNS record can point to the allocated EIP
before the public listener is enabled.

### Stage A: create the host with public ingress closed

1. Verify identity, secret metadata, tool versions, and latest `main`.
2. Create `terraform.tfvars` from the example, set the exact packaged release
   SHA, and leave `domain_name = ""`.
3. Run `terraform init -backend=false`, `terraform validate`, and a new
   provider-backed plan. Inspect account, region, AMI, EIP, VPC, empty
   ingress rules, encrypted EBS, exact S3 release objects, SSM/KMS IAM scope,
   log retention, and all changes. No unexpected destroy/replace is allowed.
4. Only after separate human approval, apply the reviewed saved plan. This
   first host has **no public listener**. Wait for `glassbox-demo.service` and
   SSM to become healthy.
5. Record Terraform outputs `instance_id`, `elastic_ip`, and
   `application_access`. The application URL is an SSM-only loopback tunnel at
   this stage.

### Stage B: enable public HTTPS

1. Add a DNS A record for the intended host pointing to `elastic_ip`. Wait for
   it to resolve publicly. Remove stale AAAA records; no IPv6 is configured.
2. Set the exact hostname in `domain_name`. Generate and inspect a second plan.
   It should update the domain String and add only TCP 80/443 ingress; it must
   not replace the EC2 instance or data volume.
3. After separate approval, apply that plan. The SG allows only TCP 80/443 from
   the internet. The IAM role reads the domain parameter but no user-data
   replacement is needed.
4. Connect with SSM and run `sudo systemctl restart glassbox-demo.service` so
   the Compose helper fetches the domain and configures Caddy for public HTTPS.
   Wait for Caddy's health check and certificate issuance. Do not invite
   testers until external HTTPS, auth, and the safe-mode API restrictions have
   passed the acceptance checks below.

Terraform commands (run after setting `app_release_ref` and checking the plan):

```powershell
$tf = "infra/terraform/aws"
terraform -chdir=$tf fmt -check -recursive
terraform -chdir=$tf init -backend=false -input=false -lockfile=readonly
terraform -chdir=$tf validate
terraform -chdir=$tf plan -input=false -var-file terraform.tfvars -out .build/glassbox.tfplan
terraform -chdir=$tf show .build/glassbox.tfplan
# Only after plan review and separate approval:
terraform -chdir=$tf apply .build/glassbox.tfplan
```

Do not enable automatic deployment from GitHub Actions. If CI deployment is
added later, use GitHub OIDC with a narrowly scoped role, environment approval,
and plan artifact review; do not add long-lived AWS keys.

## Browser access and smoke tests

For the domainless SSM-only option, in one terminal run (substitute the output
instance ID):

```powershell
aws ssm start-session --region ap-south-2 --target i-REPLACE_ME `
  --document-name AWS-StartPortForwardingSession `
  --parameters '{"portNumber":["80"],"localPortNumber":["18080"]}'
```

Open `http://127.0.0.1:18080` and enter an invited username/password in the
browser prompt. This uses Basic Auth inside the encrypted SSM tunnel. It is not
a public HTTP demonstration and has no browser-trusted TLS certificate.

After Stage B, open `https://<your-domain>`. Use the smoke helper (it prompts
for the invited credentials and does not save them):

```powershell
.\scripts\smoke-test-aws.ps1 -BaseUrl "https://<your-domain>"
```

The smoke script checks the authenticated frontend, PostgreSQL-backed API
readiness, and API liveness. It does not claim upload, EDA, generated training,
artifact, or full user-workflow success. Inspect host state over SSM without
printing `/run/glassbox/.env`:

```bash
sudo systemctl status glassbox-demo.service --no-pager
sudo docker compose --profile web --project-name glassbox \
  --env-file /run/glassbox/.env \
  -f /opt/glassbox/source/compose.yaml \
  -f /opt/glassbox/source/infra/terraform/aws/compose.aws.yaml ps
sudo findmnt --target /mnt/glassbox
sudo journalctl -u glassbox-demo.service --no-pager -n 100
```

Container logs go to the Terraform-created CloudWatch group (default
`/glassbox-demo`), each service has its own stream, logging buffers are
non-blocking, and retention is 14 days. Bootstrap/service diagnostics are in
`/var/log/glassbox-bootstrap.log` and the systemd journal.

## Deployment acceptance plan

The following is a test plan, not evidence of a live deployment. It must be run
only after a separately approved apply and DNS/auth setup. Record deployed
commit, release marker, UTC time, bounded test dataset, and screenshots/log
stream names; do not record credentials or real user data.

| Check | Procedure | Expected result |
|---|---|---|
| Terraform | Inspect the new plan before apply; check SG, IAM, AZ, EIP, EBS, S3 and actions | Correct account/region; no unexpected ingress, replacement, or destroy |
| Service boot | Wait for SSM, `glassbox-demo.service`, Compose and health checks | PostgreSQL, API, web, worker and Caddy up; API reports `queue=postgresql` |
| HTTPS | From an external network, inspect certificate hostname/chain and load URL | Trusted certificate for configured domain; HTTP redirects to HTTPS |
| Invite boundary | Try without credentials and with a valid invite | No-auth request gets 401; invited browser receives frontend and API |
| Origin/mutations | Submit a cross-origin write and a training/verify/predict request | Cross-origin write rejected; model execution returns 403 |
| Public ingress | Probe ports 22, 4173, 5432, 8000 from outside | Closed; only 80/443 TCP open after domain configuration |
| Limits | Try unsupported suffix, >10 MiB, >10,000-row, and >100-column files | Rejected before ingest; no partial upload/job is left behind |
| Upload/EDA | Upload small synthetic CSV/Parquet; run ingest and bounded EDA | Job records and result render; worker respects one-thread/2 GiB/30-minute budget |
| Admission/rate | Queue a second job while one is active; exceed API request limit in controlled test | Second job gets 429; authenticated API is throttled at configured limit |
| PostgreSQL | Create project/job, restart API/Compose, read them again | Durable queue/metadata survives container restart |
| Worker restart | Restart worker with queued work; inspect lease recovery | Queued work remains durable; expired running work is retried only when its stored retry policy authorizes it, otherwise it is marked failed, not silently lost |
| EC2 reboot | `sudo reboot`; reconnect with SSM and inspect mount/services | Docker starts after EBS mount; Compose reconstructs from pinned release; DB and home data persist |
| Certificate persistence | Restart Caddy/Compose; check HTTPS again | Caddy data/config remains on encrypted EBS and certificate continues serving |
| Logs | Inspect each CloudWatch stream after test requests/jobs | Caddy/API/worker/Postgres/web logs arrive; no database password or invite plaintext |
| Model workflows | Attempt public model training, generated-code verification, prediction, Failure Lab, comparison, advisor | Rejected in public mode; do not claim them publicly enabled |

The release's normal training, Failure Lab, Model Comparison, Improvement
Advisor, prediction, and artifact export paths remain available locally and
privately. They are intentionally unavailable to public invitees until a
defensible execution sandbox and access-control boundary are implemented and
tested.

## Resource recovery, backups, rollback, and teardown

### Service and host recovery

- `sudo systemctl restart glassbox-demo.service` refetches the SSM values,
  reuses the immutable SSM release reference, rebuilds serially, and restarts
  the stack. It can interrupt a running job; durable job state is retained and
  expired leases are recovered according to the existing retry policy.
- On EC2 reboot, the Docker systemd unit requires the EBS mount first. Compose
  containers use `restart: unless-stopped`, then the Glassbox unit re-fetches
  runtime settings and verifies health. Caddy data, PostgreSQL, and Glassbox
  home persist on the separate EBS volume.
- A bootstrap repair helper must target an instance tagged for Glassbox and
  never run `cloud-init clean` or format an initialized disk. Verify its
  cached user-data and EBS identity before running a targeted recovery.

### Backup

EBS is durable storage, not a backup. Before an upgrade or teardown:

1. Use SSM to create a PostgreSQL dump and copy it off the instance to an
   encrypted operator-controlled location. The dump contains user data.
2. Create and verify an EBS snapshot from the `persistent_volume_id` output;
   snapshots are separately billable and not created automatically. Store the
   snapshot ID and database dump location in the operator's recovery record.
3. Back up the local Terraform state to encrypted storage after a successful
   apply. Keep state and `.tfplan` files outside Git and the application
   release bucket. Do not delete the only state copy before teardown checks.

Restore requires a new EBS volume in the instance AZ, attachment, UUID mount
verification, PostgreSQL startup, and app health checks. Cross-AZ restore is
manual; it is not automated or tested here.

### Application rollback

Package a previously verified immutable commit with
`scripts/package-release.ps1 -Commit <sha>`, set `app_release_ref` to that exact
SHA, plan, inspect the two release objects and changes, apply only after
approval, then restart `glassbox-demo.service` over SSM. The packaged overlay
must come from the same commit. If the old release is incompatible with a DB
schema migration, restore a verified pre-upgrade PostgreSQL dump/snapshot;
rolling code back alone may not reverse schema changes.

### Teardown

Back up data first. The reviewed destroy removes the EC2 host, root/data EBS,
EIP, VPC/subnet/routes/IGW/SGs, release bucket and all object versions,
CloudWatch log group, and Terraform-managed release/domain parameters and IAM
resources. The separate PostgreSQL and Caddy SecureStrings remain in SSM and
must not be deleted by this stack teardown. Manually created snapshots remain
billable. Keep state until you verify the AWS inventory is empty.

```powershell
terraform -chdir=infra/terraform/aws plan -destroy -out .build/glassbox-destroy.tfplan
terraform -chdir=infra/terraform/aws show .build/glassbox-destroy.tfplan
# Only after plan review, backup verification, and separate approval:
terraform -chdir=infra/terraform/aws apply .build/glassbox-destroy.tfplan
```

`user_data_replace_on_change = true` means bootstrap changes may replace EC2.
The data volume remains a separate AZ-bound volume and the attachment moves to
the new instance, but availability is interrupted. Changing the volume size or
AZ can replace or detach storage; inspect every plan carefully. Destroying the
stack **deletes the 100 GiB data volume and all application data** unless a
verified snapshot exists. Do not remove local state needed to confirm deletion.

## Estimated AWS cost

Regional estimates use public AWS pricing references checked on 2026-10-22,
730 hours/month, Linux On-Demand `t3.large`, 30 GiB root + 100 GiB gp3, one
Elastic IP/public IPv4, 1 GB CloudWatch log ingestion, 14-day retention, and a
small source archive. Prices change. No snapshots, domain purchase, taxes,
support, above-allowance egress, or unusual log volume are included.

| Service | Basis | Approximate cost |
|---|---|---:|
| EC2 | `t3.large` at $0.0896/hour, standard CPU credit mode | $65.41/month |
| EBS gp3 | 130 GiB at $0.0912/GiB-month, baseline IOPS/throughput | $11.86/month |
| Public IPv4 | One in-use Elastic IP at $0.005/hour | $3.65/month |
| CloudWatch Logs | 1 GB ingestion at about $0.67/GB + retained storage | $0.70/month |
| S3 release objects | Small source ZIP and Compose overlay | <$0.01/month |
| Internet egress | No charge for inbound; up to 100 GB/month outbound is shared across AWS services/regions; above that varies by destination | $0 assumed under shared allowance |
| Standard SSM, S3 gateway endpoint, VPC/IGW/routes | No hourly endpoint/NAT charge | ~$0.00 |
| **Estimated always-on total** | Single host, no unusual traffic | **about $81.61/month** |

An estimated 48-hour short validation run is **about $6.00**: roughly $4.30
EC2, $0.78 EBS, $0.24 public IPv4, $0.68 logs assuming 1 GB during the
window, plus under one cent for S3. This assumes the account's shared monthly
outbound transfer allowance is not already exhausted. This is an estimate, not
a billing cap. High egress, more logs, snapshots, or taxes add cost. A stopped EC2 instance
still incurs about $11.86/month for 130 GiB EBS plus about $3.65/month for the
Elastic IP; destroy promptly after validation if the environment is no longer
needed. `t3.large` has a 30% CPU baseline; in standard credit mode sustained
above-baseline work can consume credits and then throttle. No unlimited-credit
surplus charge is enabled.

Pricing references: [EC2 T3](https://aws.amazon.com/ec2/instance-types/t3/),
[EC2 On-Demand rates](https://aws.amazon.com/ec2/pricing/on-demand/),
[EBS pricing](https://aws.amazon.com/ebs/pricing/),
[public IPv4 pricing](https://aws.amazon.com/vpc/pricing/),
[CloudWatch Logs](https://aws.amazon.com/cloudwatch/pricing/), and
[S3 pricing](https://aws.amazon.com/s3/pricing/). Recheck them before apply.

## Troubleshooting and known limits

- **No SSM connection:** check instance profile, SSM Agent status, outbound
  HTTPS, public IPv4/EIP, account/region, and operator Session Manager access.
  There is intentionally no SSH rule.
- **No Caddy certificate:** verify the A record resolves to the EIP, no stale
  AAAA exists, ports 80/443 are reachable, the Caddy SecureString is valid,
  and Caddy logs show ACME results. Do not send credentials until trusted TLS
  is valid.
- **Caddy 401:** confirm the invite is in the SSM hash allowlist; rotate with
  `create-aws-demo-auth.ps1 -ReplaceExisting`, then restart the service. The
  API identity header is set by Caddy after Basic Auth.
- **API origin rejected:** use the same application origin in the browser;
  cross-site writes are intentionally denied. Do not set CORS to `*`.
- **Bootstrap failure:** inspect `/var/log/glassbox-bootstrap.log`, cloud-init
  output, and `journalctl -u glassbox-demo.service`. Do not dump `.env`, SSM
  SecureStrings, environment blocks, or debug logs containing secret values.
- **Data volume/mount issue:** identify the device by EBS NVMe serial, verify
  filesystem UUID and `/mnt/glassbox` mount before repair. Bootstrap refuses
  unknown signatures and never formats an initialized ext4 volume.
- **Worker or queue issue:** inspect PostgreSQL/worker logs and job lease
  status. PostgreSQL preserves job records; expired running jobs only retry if
  their existing queue policy marks them safe to retry.
- **Terraform user-data change:** with `user_data_replace_on_change = true`,
  Terraform replaces the EC2 instance. The EBS data volume is separately
  managed but still requires a reviewed attachment transition and recent
  backup.
- **Destroy:** the Terraform-managed data EBS is deleted. Terraform cannot
  remove manually created snapshots or the separate SecureStrings; inspect
  residual resources and charges explicitly.

This is a single-AZ, single-EC2 portfolio demo without automatic backups,
autoscaling, HA, application tenancy, a WAF, login-attempt throttling at the
Caddy edge, or a hardened generated-code sandbox. It is not a production
multiuser service and is not suitable for unrestricted public training. The
new public stack is not deployed or live-tested until its separate apply
approval and external acceptance run.
