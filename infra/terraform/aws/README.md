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
  create the SSM parameter, and start an SSM session. See the [official Windows
  installation instructions](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
  (current-user installation does not require administrator rights).
- AWS Session Manager plugin installed locally (see the
  [official Windows install steps](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-windows.html); installation requires administrator rights).
- Git and PowerShell 7 on Windows (or PowerShell 7 on another platform for the
  packaging helper; secret creation uses Windows ACLs).
- Docker Compose v2 is installed automatically on the EC2 host.
- `ap-south-2` (Asia Pacific, Hyderabad), where account-specific checks found
  `t3.large` in all three available AZs. `t3a.large` is not offered there.

The operator needs a private copy of the repository and a working AWS identity.
This configuration does not create access keys, store AWS credentials, or use
GitHub Actions to deploy.

## First deployment

From the repository root in PowerShell:

```powershell
$region = "ap-south-2"
$expectedAccountId = "876982715945"
$account = (aws sts get-caller-identity --region $region --query Account --output text).Trim()
if ($account -ne $expectedAccountId) { throw "Wrong AWS account; no deployment or secret change is allowed." }
.\scripts\create-aws-db-secret.ps1 -Region $region -ExpectedAccountId $expectedAccountId
.\scripts\package-release.ps1 -Commit cafe66aee9ace5465c7dc859e23e4b64ff2e2253
```

Copy the printed 40-character commit into `app_release_ref` in
`infra/terraform/aws/terraform.tfvars`. The release archive embeds that commit
SHA and EC2 verifies it before fetching the database secret. Terraform uploads
the Compose overlay under a path containing the same SHA and its content hash;
bootstrap verifies the downloaded hash before starting services. Create a
private variables file from the example, then review and
confirm the pinned Ubuntu AMI for the chosen region before applying. The
example pins the current verified main commit and a Canonical Ubuntu 24.04
amd64 AMI resolved in `ap-south-2`. The pinned AMI is `ami-08ba72c10f98c925f`;
the selected `ap-south-2a` maps to `aps2-az1` in the verified account. Recheck
both values before recreating the host or changing accounts/regions.

```powershell
Copy-Item infra/terraform/aws/terraform.tfvars.example infra/terraform/aws/terraform.tfvars
Push-Location infra/terraform/aws
terraform fmt -check -recursive
terraform init -backend=false -input=false -lockfile=readonly
terraform validate
terraform plan -input=false -var-file terraform.tfvars -out .build/glassbox.tfplan
terraform show .build/glassbox.tfplan
Pop-Location
```

`terraform.tfvars.example` pins the current verified `main` commit SHA and a
region-specific AMI. If deploying a different commit, set `app_release_ref` to
the exact SHA printed by the packaging helper. Plans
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

The local Terraform state records resource identifiers, network configuration,
and rendered bootstrap metadata; it does not contain the SSM SecureString
value. Saved plans can expose equivalent deployment details, so store both
only on an encrypted operator device. After a successful apply, copy
`terraform.tfstate` to the operator's encrypted backup location before
replacing the workstation or checkout. Do not put it in the release bucket.
The AWS password is temporarily present in an ACL-restricted Windows temp file
while the helper calls AWS CLI, then the helper removes that directory.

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

The EC2 role reads only the named release ZIP, Compose overlay, and three named
SSM parameters (one SecureString password and two standard release references),
and writes logs to the configured CloudWatch group (default `/glassbox-demo`).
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
   overlay and updates both release-reference parameters; it does not restart
   the existing EC2 instance.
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

## Short-lived deployment and rollback checklist

Use a planned validation window of at most 48 hours. At the documented
`ap-south-2` sizes, two days of a running host, 130 GiB of gp3, one public IPv4,
and 1 GB of log ingestion estimate to about **$6.00**, excluding unusual
internet egress, taxes, support, and snapshots. Stopping the host does not stop
EBS charges; both volumes cost about $11.86/month until deleted. Destroying the
stack deletes the data EBS volume and its PostgreSQL records, datasets, jobs,
scripts, and model artifacts.

1. Record the target account and region with `aws sts get-caller-identity`
   (`876982715945` / `ap-south-2`) and confirm the operator can use SSM. Do not
   proceed in a production account.
2. Choose the exact immutable source commit. Run
   `scripts/package-release.ps1 -Commit <40-character-sha>` and copy its SHA
   unchanged to `app_release_ref`; create the password SecureString using the
   same region and parameter name configured in `terraform.tfvars`. The helper
   checks the account and refuses an existing parameter; its PutParameter
   request uses `Overwrite=false` to close the check/write race.
3. Run format, init, validate, and a saved plan. Verify the account, region,
   AMI, EBS sizes, zero-ingress security group, exact S3 release object, and
   that the plan contains no destroy or replace action for existing data.
4. After a human approves the plan, apply that exact plan. Wait for SSM, start
   the local 4173 port forward, run `scripts/smoke-test-aws.ps1`, and check
   `sudo systemctl status glassbox-demo.service` and `docker compose ps` over
   SSM.
5. Use only a small synthetic dataset. Run the acceptance rows for persistence,
   upload/EDA, one bounded training job, Failure Lab, Model Comparison,
   Improvement Advisor, artifact export, service restart, and EC2 stop/start.
   Save bounded evidence and the deployed commit SHA; do not upload real data.
6. If retaining data, take and verify a PostgreSQL dump and EBS snapshot before
   teardown. Otherwise explicitly accept permanent deletion of the EBS volume.
7. Run the destroy plan, inspect all actions, and apply the reviewed destroy
   plan. Delete the separately managed DB password SecureString, then verify
   the EC2 instance, volumes, bucket, log group, and snapshot inventory are
   gone. Retain the encrypted Terraform state backup only as long as required.

For application rollback, package the previous known-good application commit,
set `app_release_ref` to that exact SHA, and upload it with a reviewed
Terraform plan. If the deployment overlay also changed, restore the matching
known-good `compose.aws.yaml` from its infrastructure commit before planning;
the overlay digest is derived from that file. Then run
`sudo systemctl restart glassbox-demo.service` over SSM. The data volume
survives a service restart. If the release changed database schema,
restore a verified pre-upgrade PostgreSQL backup and matching EBS snapshot
instead of assuming that the schema migration is reversible. A failed initial
deployment can be cleaned up with the reviewed destroy procedure above.

## Reproducible checks

```powershell
terraform -chdir=infra/terraform/aws fmt -check -recursive
terraform -chdir=infra/terraform/aws init -backend=false
terraform -chdir=infra/terraform/aws validate
```

The PR workflow runs those checks plus Checkov. Neither CI nor these commands
apply infrastructure. A successful validation says the configuration parses;
it does not prove AWS provisioning, service health, or application acceptance.
