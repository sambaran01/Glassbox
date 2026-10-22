# AWS deployment architecture and acceptance

## Decision

Use one EC2 instance running the repository's existing Docker Compose stack.
The current API, worker, PostgreSQL database, and React UI already have a
tested single-host topology and share local Glassbox home storage. The
PostgreSQL queue is durable, but it does not replace the same-host SQLite
metadata coordination or shared filesystem lock. A single host therefore
preserves current behavior without adding application adapters or claiming
multi-host support.

The existing [Compose contract](../frontend-and-compose.md) documents the
same-host SQLite coordination, shared volume, PostgreSQL queue, and missing
application authentication this design preserves.

This is a **restricted single-user demonstration**. The API has no user
authentication or authorization. Access is through an authenticated AWS SSM
port-forward from the operator's machine. The app executes generated training
code in a monitored subprocess; that is not an OS sandbox. The runtime network
overlay blocks container internet egress, the containers cannot reach EC2
instance metadata, and the worker has memory/CPU-admission limits, but these
controls do not make arbitrary code safe for an untrusted multi-user service.

## Architecture

```mermaid
flowchart LR
    Operator[Operator with AWS SSM permission]
    SSM[Systems Manager Session Manager]
    EC2[Ubuntu 24.04 EC2<br/>t3.large, x86_64, 2 vCPU / 8 GiB]
    Web[React static UI<br/>Compose web :4173]
    API[FastAPI<br/>Compose api :8000]
    Worker[Glassbox worker<br/>one process, 4 GiB container cap]
    PG[(PostgreSQL 16<br/>Compose service)]
    Disk[(Encrypted gp3 EBS<br/>PostgreSQL + shared Glassbox home)]
    Role[EC2 instance role]
    Secret[SSM SecureString<br/>PostgreSQL password]
    Release[S3 private bucket<br/>pinned source ZIP + deployment overlay]
    Logs[CloudWatch Logs<br/>14-day retention]
    Internet[Internet gateway<br/>host egress only]

    Operator -->|SSM port forward 4173| SSM
    SSM --> EC2
    EC2 --> Web
    Web -->|internal Compose network| API
    API -->|durable queue| PG
    Worker -->|claims and runs jobs| PG
    API -->|same local volume| Disk
    Worker -->|same local volume| Disk
    PG --> Disk
    EC2 --> Role
    Role -->|GetParameter| Secret
    Role -->|GetObject exact release key| Release
    EC2 -->|awslogs driver| Logs
    EC2 -->|packages, SSM, Docker Hub| Internet
```

The deployment targets `ap-south-2` (Asia Pacific, Hyderabad), using
`ap-south-2a` / zone ID `aps2-az1` in the verified account. The account's EC2
API reports `t3.large` available in `ap-south-2a`, `ap-south-2b`, and
`ap-south-2c`; `t3a.large` is not offered in this region. The selected
`t3.large` is x86_64 with 2 vCPU and 8 GiB RAM. The pinned AMI
`ami-08ba72c10f98c925f` is Canonical Ubuntu 24.04 amd64 with an EBS root.

Terraform creates one VPC and public subnet in one AZ, internet gateway and
route, an S3 gateway endpoint, a security group with **no ingress rules**, an
EC2 instance/profile/role, encrypted root and persistent gp3 volumes, private
source bucket, source object, SSM release reference, and CloudWatch log group.
The subnet gives the host a public IPv4 for outbound connections to SSM,
package repositories, and image registries. The public IPv4 does not make an
application endpoint reachable: the security group has no inbound rule, and
Compose binds application ports to host loopback.

The EC2 role uses `AmazonSSMManagedInstanceCore` for Session Manager and a
custom policy scoped to the one release ZIP, one Terraform-reviewed Compose
overlay, three parameter ARNs, and this log group's streams. Containers receive
no AWS credentials. IMDSv2 is required
with hop limit 1. The static SSM DB password is fetched only at service start
into `/run` (tmpfs); generated host environment files are mode 0600. The app
container environment includes the DB URL, so a root/Docker administrator can
read it. This is an operator-owned demo, not a tenant boundary.

EBS volumes are encrypted with the AWS-managed EBS KMS key, S3 source archives
use SSE-S3 AES-256, and CloudWatch Logs uses its AWS-owned encryption key by
default. This avoids a customer-managed KMS key's recurring charge for the
restricted demo. See AWS documentation for [EBS encryption](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-encryption.html),
[S3 SSE-S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingServerSideEncryption.html),
and [CloudWatch encryption at rest](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/data-protection.html).

The persistent disk is separate from the EC2 root disk, encrypted, and mounted
under `/mnt/glassbox`. The AWS Compose overlay maps the existing `postgres-data`
and `glassbox-home` named volumes to directories on that disk. It preserves the
current PostgreSQL queue and shared local metadata, dataset, artifact, and
generated-script paths. Terraform does not replace application storage with
S3, or replace the worker with SQS/Batch. The private S3 bucket stores the
source ZIP and the Compose overlay reviewed in the Terraform plan, so bootstrap
does not require a GitHub token and the app release commit need not contain
unmerged deployment files. The packaging helper embeds the exact Git SHA in
the archive and bootstrap checks it against the release parameter before
reading the database secret. The overlay object key includes both that release
SHA and the overlay's SHA-256; a standard SSM parameter carries the active
overlay hash, and bootstrap verifies the downloaded overlay bytes. Terraform
publishes each object before updating its reference. Reboots and service
restarts therefore reuse the exact app archive and overlay selected by the
applied plan. Bootstrap-script changes replace the instance so cloud-init
updates are not silently left unapplied; the encrypted data volume remains a
separate resource and is reattached.

The overlay puts Compose services on an internal Docker network, drops Linux
capabilities for API/worker/web, enables `no-new-privileges`, caps PostgreSQL
at 1 GiB and web at 256 MiB, and sends bounded non-blocking stdout/stderr to
CloudWatch Logs. API is capped at 1 GiB and worker at 4 GiB; Glassbox's existing
resource budget starts at 2 GiB and one thread. One worker executes one job at
a time. The default 2 GiB job budget is below the 4 GiB worker cgroup cap and
is intended for small synthetic validation data. Glassbox's current admission
check uses reported system RAM and does not derive a maximum from the worker's
4 GiB cgroup limit; operator-supplied larger budgets can therefore be killed
by the container memory limit before the process watchdog threshold. Keep demo
jobs at or below the 2 GiB configured budget. No AWS workload benchmark has
verified larger jobs. No worker health signal is claimed because Compose
currently lacks a reliable worker liveness check. CloudWatch Logs and Compose
health checks are configured; no paging or alerting alarms are configured.
The non-blocking log driver can drop buffered records if CloudWatch remains
unavailable until its per-container buffer fills.

## Architecture alternatives

Monthly amounts below use the AWS Price List API rates returned for
`ap-south-2` on 2026-10-22, 730 hours/month, Linux, before taxes, support,
backups, unusual logs, or internet transfer. Regional prices can change.

| Option | Approximate always-on baseline | Workload fit | Cost/operations tradeoff |
|---|---:|---|---|
| EC2 + Compose (selected) | **about $81.61/month** at 2 vCPU/8 GiB plus 130 GiB gp3, public IPv4, and 1 GB logs | Directly matches the existing one-host Compose, PostgreSQL and shared-volume behavior; one worker | Lowest service count and preserves current runtime. One AZ/host is a single point of failure; upgrades and recovery are operator-managed. |
| ECS Fargate + RDS + EFS | Higher than the EC2 option after always-on task compute, database, shared storage, networking, and optional ALB | Can run containers, but current SQLite coordination and local artifact home are not multi-host-safe | Better managed task replacement and independent scaling, but requires app-level shared-storage/DB changes, network design, deployment pipeline, and more services. A NAT gateway or public task addresses change cost/security. |
| ECS on EC2 | Instance compute starts near the selected EC2 cost, before storage/logs | Can schedule containers on a host, but does not solve shared metadata/storage or single-host failure | Adds ECS cluster, capacity-provider, task-definition, and rollout complexity without current application benefit. |

An AWS regional Fargate comparison was not priced for this change. A RDS
database, durable shared files, load balancer or public task IPs, CloudWatch,
and data transfer would add charges. The current app is not ready to move to multiple API/worker hosts until its
metadata and shared-artifact coordination boundaries are changed and verified.

## Estimated monthly cost

| Resource | Assumption | Estimate |
|---|---|---:|
| EC2 | `t3.large`, standard CPU credit mode, Linux, 730 h at $0.0896/h | $65.41 |
| EBS gp3 | 30 GiB root + 100 GiB persistent data at $0.0912/GiB-month; baseline IOPS/throughput | $11.86 |
| Public IPv4 | One public address at $0.005/h, needed for low-cost outbound access without NAT | $3.65 |
| CloudWatch Logs | 1 GB ingested at $0.67/GB plus 14-day storage at $0.03/GB-month | $0.70 |
| Private release S3 | One ~31 MB source ZIP for the pinned commit, one small Compose overlay, a few requests, same-region EC2 download | <$0.01 |
| SSM Parameter Store | Standard String/SecureString parameters | $0.00 |
| S3 gateway endpoint | Gateway endpoint has no hourly endpoint charge | $0.00 |
| Internet transfer | Small validation traffic; assumes an eligible account's global 100 GB/month allowance | $0.00 |
| **Estimated total** | Approximate 730-hour month in `ap-south-2` | **about $81.61/month** |

Actual rates vary by region, date, CPU-credit use, storage, and traffic. The
estimate excludes EBS snapshots, extra data transfer, extra log ingestion,
AWS support, and any optional backups. A burstable `t3.large` has 2 vCPU and
8 GiB, earns 36 CPU credits/hour, and has a 30% baseline. In standard mode,
sustained CPU above baseline can exhaust its credit balance and reduce
available performance; there are no unlimited-mode surplus-credit charges.
Measure Glassbox workloads before increasing
concurrency or claiming cloud-scale capacity. The host and 100 GiB data volume
continue billing while running. Stopping the instance reduces compute charges;
the EBS volumes continue billing, and the automatically assigned IPv4 is
released until the instance starts again. Destroy the stack when finished.

Release S3 keys are content-addressed by application SHA and overlay hash.
That keeps rollback artifacts immutable, but old current objects remain in the
bucket until stack teardown; the 90-day lifecycle rule only removes older
versions of the same key. A 31 MB source archive costs well under $0.01/month
at the Hyderabad S3 Standard rate of $0.024/GB-month for the first tier, but repeated deployments accumulate this
small storage charge while the bucket remains.

For 48 hours, the same assumptions estimate approximately **$6.00**: $4.30 EC2,
$0.78 EBS, $0.24 public IPv4, and about $0.68 CloudWatch ingestion plus retained
storage. This assumes 1 GB of logs during that window and prorates storage using
730 hours per month. S3 release storage and requests are below one cent for the
small package. EBS continues to cost about
$11.86/month while stopped. Internet transfer, snapshots, tax, and support are
excluded. No NAT gateway, load balancer, RDS, or paid KMS key is planned.

Pricing references: [EC2 T3](https://aws.amazon.com/ec2/instance-types/t3/),
[EBS gp3](https://aws.amazon.com/ebs/pricing/), [public IPv4 and VPC](https://aws.amazon.com/vpc/pricing/),
[CloudWatch Logs](https://aws.amazon.com/cloudwatch/pricing/),
[S3](https://aws.amazon.com/s3/pricing/), and the regional AWS Price List API
query. Recheck these before provisioning.

## Prerequisites and configuration

See [Terraform instructions](../../infra/terraform/aws/README.md) for the
exact commands. Required tools are Terraform 1.16.5, AWS CLI v2, the Session
Manager plugin, Git, and PowerShell 7. Use an AWS identity for Terraform and
operator administration; the EC2 host receives an IAM role, not access keys.
GitHub Actions do not receive AWS credentials.

Before the first plan, create the `SecureString` parameter
`/glassbox-demo/postgres-password` by default, with
`scripts/create-aws-db-secret.ps1 -Region ap-south-2 -ExpectedAccountId 876982715945`.
The helper verifies the account, checks SSM metadata without reading a value,
refuses an existing parameter, and sends `Overwrite=false` to close the
check/write race. It generates a 32-byte random secret, writes a short-lived
owner-only request file, then sends it to Parameter Store using the AWS-managed
`alias/aws/ssm` KMS key.
The infrastructure role can decrypt only this parameter through SSM. This
helper is for initial creation and deliberately refuses rotation. Rotate the
secret through a separately reviewed database operation; simply changing the
parameter for an existing database would break PostgreSQL authentication.

Package the verified main release with
`scripts/package-release.ps1 -Commit cafe66aee9ace5465c7dc859e23e4b64ff2e2253`
and use that SHA as `app_release_ref`. The Terraform example pins the same SHA
and the verified Canonical Ubuntu 24.04 amd64 AMI for `ap-south-2`.
The Terraform AMI data source follows Canonical's current stable regional
parameter only when `ami_id` is null. Package source and Docker
dependencies are pinned in the repository; Ubuntu host packages are installed
from official repositories at bootstrap time and are not byte-for-byte
reproducible.

Required runtime settings are generated by Terraform/bootstrap: `AWS_REGION`,
`GLASSBOX_LOG_GROUP`, `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD`,
`GLASSBOX_DATABASE_URL`, `GLASSBOX_MEMORY_GB=2`, `GLASSBOX_THREADS=1`,
`GLASSBOX_TIME_MINUTES=30`, API memory 1 GiB, and worker memory 4 GiB. Uploads
retain the application's current 100 MiB API limit. CORS stays empty for the
same-origin static UI. Local `.env.example` credentials are not used.

## Deployment and validation

1. Review the account and region with `aws sts get-caller-identity`.
2. Create the SecureString and package an immutable commit.
3. Run `terraform fmt -check -recursive`, `terraform init -backend=false`, and
   `terraform validate`.
4. Run `terraform plan -out=...`; review all resources, AMI, account, AZ, open
   egress, and single-AZ limitations. Never apply a plan you have not reviewed.
5. After explicit approval, run `terraform apply <reviewed-plan>`.
6. Start the SSM forward to local port 4173, then run
   `scripts/smoke-test-aws.ps1`.
7. Complete the end-to-end acceptance matrix below before describing the app as
   deployed and accepted.

Static validation checks HCL and provider schema only. A provider-backed plan
queries the target account and may refresh cloud metadata but creates no
resources. Only a reviewed `apply` is an AWS deployment. Only the application
acceptance run establishes the user flows in the environment.

The PR workflow runs Terraform formatting, init without backend, validation,
and Checkov. It has no AWS identity, no OIDC trust, and no deploy/apply step.
Later authenticated CI can use GitHub OIDC with a restricted role trust for
the repository and protected environment, separate plan/apply permissions,
and human approval. Do not add long-lived AWS keys to GitHub secrets.

## Deployment acceptance test plan

Run after `scripts/smoke-test-aws.ps1` passes. Use a small synthetic CSV with
no sensitive or real user data. Record release SHA, Terraform outputs, UTC
timestamps, job IDs, resource budget, and bounded logs in the deployment
record. The application's existing M6 browser acceptance flow is the canonical
functional path; see [M6 acceptance](../acceptance/m6-final-v1.md). On the AWS
demo use a smaller synthetic dataset and lower duration budget if required by
the 2 GiB admission policy, while preserving all frozen safety checks.

| Acceptance step | Procedure | Expected evidence |
|---|---|---|
| Terraform create | Review then apply the plan in an isolated demo account/region | Instance, SG with zero ingress rules, role, bucket, log group, and encrypted volumes in plan/state |
| Instance/service health | SSM port forward; run smoke script; inspect `docker compose ps` and CloudWatch streams | Frontend 200, API ready with `queue=postgresql`, DB healthy; worker running (no worker health claim) |
| PostgreSQL persistence | Submit a small workflow, restart API/worker services without removing volumes, read jobs again | Queue and API state survive container restart |
| Dataset upload and EDA | Upload synthetic CSV in UI, await ingestion, run EDA | Registered dataset and bounded report; analysis mode/Decision Ledger evidence shown |
| Planning and approval | Generate plan, inspect ledger/evidence and approve exact plan identity | No automatic suspicious-column deletion; explicit user acknowledgement preserved |
| Training | Run one supported small in-memory trainer | Worker completes a job within admission; generated `training.py` is packaged and equals executed source |
| Failure Lab | Submit a bounded analysis from a verified training package | Durable job result, evidence and limitations visible; no mutation/retraining |
| Model Comparison | Compare two supported successful models on same frozen rows | Verified paired comparison and aligned row identity |
| Improvement Advisor | Request advice from supported verified evidence | Recommendations are read-only; no plan or training changes occur |
| Artifact export | Download package and exact `training.py`; verify manifest | Hashes match manifest; generated code and package exports are present |
| Service restart | `sudo systemctl restart glassbox-demo.service`; repeat readiness and load previous dataset/jobs | Services recover and PostgreSQL plus Glassbox home persist on data EBS |
| Host recovery | Stop/start instance, verify SSM reconnect and repeat smoke | Attached EBS and Compose stack recover after reboot |

Capture failures with job IDs and redacted logs. Do not upload raw datasets,
passwords, generated model files, or unbounded logs into CI. This acceptance has
not been run as part of infrastructure authoring; it requires an approved AWS
deployment.

## Backup and recovery

The 100 GiB encrypted data volume is durable across EC2 instance replacement
while it remains in the same AZ, but persistence is not a backup. Terraform
does not create snapshots or copy user datasets/artifacts to S3. Take a
consistent PostgreSQL backup with `pg_dump` and an EBS snapshot using an
operator identity with the required permissions before upgrades or teardown.
For a coordinated snapshot, stop worker/API writes, run `pg_dump` to a protected
location, flush/stop PostgreSQL cleanly, then snapshot the volume; do not assume
a crash-consistent block snapshot is an application-consistent backup. Test
restoration on a separate volume and instance before relying on it. Protect
backup access and encryption separately. EBS snapshot storage continues to
bill after this stack is destroyed.

If EC2 is replaced in the same AZ, Terraform detaches and reattaches the
persistent volume. If the AZ or volume is lost, restore a snapshot to a new
volume in the target AZ and update the attachment/mount path. Cross-AZ recovery
is manual and not automated or tested here. The S3 bucket is only deployment
source and is force-deleted at teardown; do not place app data or backups in
it.

## Troubleshooting

- No SSM connection: confirm the EC2 instance has a public IP, outbound HTTPS,
  instance profile, SSM agent, and the operator has Session Manager permission.
  The design intentionally has no SSH ingress.
- Bootstrap failed: read `/var/log/glassbox-bootstrap.log` and cloud-init output
  over SSM. Check the source object, SecureString parameter name/KMS key, and
  Docker package repository reachability.
- Service exits on startup: run `sudo systemctl status glassbox-demo.service`,
  `sudo journalctl -u glassbox-demo.service`, and inspect
  `docker compose -f compose.yaml -f infra/terraform/aws/compose.aws.yaml logs`.
- Persistent data not mounted: check `lsblk`, the EBS attachment/AZ, `/etc/fstab`,
  and `mountpoint /mnt/glassbox`. Bootstrap identifies the NVMe device by its
  EBS volume serial because device enumeration can change across starts; see
  [AWS EBS NVMe guidance](https://docs.aws.amazon.com/ebs/latest/userguide/identify-nvme-ebs-device.html).
  Do not format a disk that contains data.
- API not ready: inspect PostgreSQL and API logs, confirm PostgreSQL health, and
  verify `queue=postgresql`; do not silently switch to SQLite.
- Worker not consuming jobs: inspect worker logs and its shared `/mnt/glassbox`
  home. A running process is not the same as a passing worker liveness check.
- Out of memory/admission rejection: keep the resource budget and one-worker
  admission behavior; increase instance/storage settings only after measuring.
- Browser upload fails: retain the current 100 MiB limit; check synthetic file
  size and API error details.

## Teardown and known limits

Use the documented reviewed `terraform plan -destroy` and `terraform apply`
commands in the Terraform README. Destroying this stack deletes the application
data EBS volume. The separately created password parameter is retained unless
explicitly deleted. Any snapshots remain billable.

This design has one AZ, one EC2 instance, one worker, no autoscaling, no
automatic snapshots, no high availability, no TLS browser endpoint, no app
authentication, no tenant isolation, and no hardened OS sandbox for generated
code. SSM access is administrative shell access. The internal Docker network
blocks service egress but is not a kernel or process security boundary. The
instance's root user can inspect container environment and data. Do not use
production, sensitive, or third-party datasets and do not expose it publicly.
No AWS resources are provisioned automatically by Terraform validation or CI.
