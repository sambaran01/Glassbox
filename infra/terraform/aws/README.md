# Glassbox AWS restricted demonstration

This Terraform root deploys the existing Compose application to one Ubuntu EC2
instance. PostgreSQL, API, worker, and static React UI run on that host. It is a
restricted, single-user demonstration: the app has no authentication and must
not be exposed to the public internet. No AWS resources are created until an
operator explicitly runs `terraform apply`.

See [AWS architecture, cost, and acceptance](../../../docs/deployment/aws.md)
for the decision record, security limits, cost assumptions, deployment steps,
backup notes, and complete acceptance matrix.

## Prerequisites

- Terraform CLI 1.16.5 (the CI version; configuration accepts 1.8 through 1.x).
- AWS CLI v2 with an operator identity allowed to manage the listed resources,
  create the SSM parameter, and start an SSM session.
- AWS Session Manager plugin installed locally (see the
  [official install steps](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)).
- Git and PowerShell 7 on Windows (or PowerShell 7 on another platform for the
  packaging helper; secret creation uses Windows ACLs).
- Docker Compose v2 is installed automatically on the EC2 host.
- A region that offers `t3a.large` and Ubuntu 24.04 amd64; defaults and costs
  use `us-east-1`.

The operator needs a private copy of the repository and a working AWS identity.
This configuration does not create access keys, store AWS credentials, or use
GitHub Actions to deploy.

## First deployment

From the repository root in PowerShell:

```powershell
$region = "us-east-1"
$account = aws sts get-caller-identity --query Account --output text
aws sts get-caller-identity --region $region
.\scripts\create-aws-db-secret.ps1 -Region $region
.\scripts\package-release.ps1 -Commit HEAD
```

Copy the printed 40-character commit into `app_release_ref` in
`infra/terraform/aws/terraform.tfvars`. The release archive must represent that
exact commit. Create a private variables file from the example, then review and
confirm the pinned Ubuntu AMI for the chosen region before applying. The
example pins an AMI resolved for `us-east-1`; select a region-specific AMI and
availability zone if you change regions:

```powershell
Copy-Item infra/terraform/aws/terraform.tfvars.example infra/terraform/aws/terraform.tfvars
terraform -chdir=infra/terraform/aws fmt -recursive
terraform -chdir=infra/terraform/aws init -backend=false
terraform -chdir=infra/terraform/aws validate
terraform -chdir=infra/terraform/aws plan -out=.build/glassbox.tfplan
```

`terraform.tfvars.example` already contains the current verified `main` commit
SHA and a pinned `us-east-1` AMI. If deploying a different commit, set
`app_release_ref` to the exact SHA printed by the packaging helper. Plans
require AWS credentials because they query the account and read AWS provider
metadata; if `ami_id` is null they also resolve Canonical's current Ubuntu AMI.
The app release ZIP and Terraform-reviewed Compose overlay upload only during
apply. Inspect the account, region, AMI, instance, network rules, both S3
objects, and retained EBS volume in the plan. **Only after a
human reviews and approves it**, run:

```powershell
terraform -chdir=infra/terraform/aws apply .build/glassbox.tfplan
```

Terraform writes local state under this directory. Keep it private, backed up,
and encrypted at rest. The configuration contains no Terraform backend, so
state is not uploaded to AWS or shared with CI. Never commit `terraform.tfstate`,
plan files, `.build`, or `terraform.tfvars`.

## Connect and check health

Copy the `instance_id` Terraform output. In one terminal, start a port-forward:

```powershell
aws ssm start-session --region $region --target i-REPLACE_ME `
  --document-name AWS-StartPortForwardingSession `
  --parameters '{"portNumber":["4173"],"localPortNumber":["4173"]}'
```

Open `http://127.0.0.1:4173` in the local browser. In another terminal:

```powershell
.\scripts\smoke-test-aws.ps1
```

The tunnel uses the SSM operator identity. The EC2 security group contains no
ingress rules; there is no SSH key or public web listener. To open a host shell
for administration, use `aws ssm start-session --region $region --target
i-REPLACE_ME` and run commands as the `ssm-user` (use `sudo` where needed).

The EC2 role reads only the named release ZIP, Compose overlay, and two named
SSM parameters, and writes logs to the configured CloudWatch group (default
`/glassbox-demo`).
If changing `name_prefix`, set `db_password_parameter_name` and the secret
script's `-Name` to the same prefix.
The DB password must be a 64-character
hexadecimal SSM `SecureString` encrypted with `alias/aws/ssm`; Terraform never
receives its value. The parameter should exist before apply because the host
starts the stack after bootstrap.

## Updating Glassbox

1. Choose an immutable commit SHA and regenerate the source ZIP with
   `scripts/package-release.ps1 -Commit <sha>`.
2. Set `app_release_ref` to the same SHA in `terraform.tfvars`.
3. Review and apply the Terraform plan. This uploads the archive and Compose
   overlay and updates the release reference parameter; it does not restart the
   existing EC2 instance.
4. In an SSM shell, run `sudo systemctl restart glassbox-demo.service`.

The service downloads the pinned archive, fetches the SSM password into `/run`
(tmpfs), and rebuilds Compose images. PostgreSQL, datasets, jobs, generated
training scripts, and model artifacts remain on the separate encrypted EBS
volume. A restart is disruptive while containers rebuild.

## Logs and health

- Frontend: `GET /healthz` through the local tunnel.
- API and durable queue: `GET /api/v1/ready`, expected `status=ready` and
  `queue=postgresql`.
- API liveness: `GET /api/v1/health`.
- PostgreSQL and API have Compose health checks. Compose has no worker liveness
  check; a running container is not proof that the worker can claim a job.
- Container stdout/stderr goes to the `/glassbox-demo` CloudWatch log group
  with 14-day retention and non-blocking log buffers.
- Host bootstrap diagnostics are in `/var/log/glassbox-bootstrap.log` and
  cloud-init output. Access them over SSM.

## Teardown

To avoid ongoing charges, remove resources when the demonstration is finished.
First preserve any required app data using the recovery procedure in
`docs/deployment/aws.md`. Then review destruction:

```powershell
terraform -chdir=infra/terraform/aws plan -destroy -out=.build/glassbox-destroy.tfplan
terraform -chdir=infra/terraform/aws show .build/glassbox-destroy.tfplan
```

After reviewing the plan and confirming app data is backed up, run:

```powershell
terraform -chdir=infra/terraform/aws apply .build/glassbox-destroy.tfplan
```

Destroy removes the instance, VPC, private release ZIP/bucket, log group,
parameters created by Terraform, and persistent EBS data volume. The separately
created DB password SecureString is not managed by Terraform and remains in
Parameter Store until explicitly deleted. Delete it only after confirming it
is no longer needed:

```powershell
aws ssm delete-parameter --region $region --name /glassbox-demo/postgres-password
```

Terraform's `force_destroy` on the release-only bucket is intentional; it never
contains app datasets or model artifacts. EBS snapshots created manually are
separate billable resources and are not removed by this stack.

## Reproducible checks

```powershell
terraform -chdir=infra/terraform/aws fmt -check -recursive
terraform -chdir=infra/terraform/aws init -backend=false
terraform -chdir=infra/terraform/aws validate
```

The PR workflow runs those checks plus Checkov. Neither CI nor these commands
apply infrastructure. A successful validation says the configuration parses;
it does not prove AWS provisioning, service health, or application acceptance.
