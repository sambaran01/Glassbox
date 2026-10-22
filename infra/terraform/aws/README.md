# Glassbox AWS demo

Terraform creates one Ubuntu 24.04 `t3.large` in `ap-south-2`, encrypted 30 GiB root and 100 GiB application EBS volumes, private/versioned/encrypted S3 release storage, IAM and SSM access, CloudWatch container logs, and CloudFront with an AWS supplied `cloudfront.net` HTTPS URL. Docker Compose runs PostgreSQL, FastAPI, the worker, and React/NGINX. No domain, Caddy, ALB, NAT, or SSH key is needed.

```mermaid
flowchart LR
  Browser[Invited browser] -->|HTTPS| CF[CloudFront invite gate]
  CF -->|HTTP with origin token| Web[EC2 NGINX :8080]
  Web --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  Worker[ML worker] --> DB
  API --> Disk[(Encrypted EBS)]
  Worker --> Disk
  EC2[EC2 host] --> Logs[CloudWatch]
  S3[Private release S3] --> EC2
  SSM[Session Manager] --> EC2
```

CloudFront redirects viewer HTTP to HTTPS. A CloudFront Function requires Basic authentication with a Terraform-generated 40-character password. Only a SHA-256 verifier enters the function; it removes the Authorization header before forwarding. CloudFront adds a separate 64-character origin token. EC2 ingress on port 8080 is restricted to the AWS CloudFront origin-facing managed prefix list, and NGINX rejects requests without the token. PostgreSQL, API, worker, and Docker management ports have no public ingress. **CloudFront to EC2 uses HTTP; this is not end-to-end TLS.** Do not upload confidential datasets. All invited testers share one workspace, not private accounts.

The current public API policy allows bounded uploads, ingest/profiling, EDA, planning, plan validation/approval, and Decision Ledger inspection. It deliberately disables model training and generated-code execution, prediction, Failure Lab, Model Comparison, and Improvement Advisor submissions. The worker has DB credentials and shared storage; Docker resource limits alone are not a safe sandbox. The complete workflow remains available in the local/private deployment. Do not bypass the public restrictions to claim full public workflow support.

## Prerequisites

- AWS account `876982715945`, with EC2/EBS/VPC, CloudFront, S3, IAM, SSM, CloudWatch and KMS alias lookup permissions. The provider rejects another account.
- A separately created `/glassbox-demo/postgres-password` SSM SecureString in `ap-south-2`. Terraform never reads, modifies, or deletes it. Use `scripts/create-aws-db-secret.ps1` only if missing.
- Terraform 1.8+, PowerShell 7, Git, Docker Compose for local checks, AWS CLI v2 and Session Manager plugin for administration.
- `t3.large` quota and capacity in the selected AZ. Confirm the pinned Ubuntu 24.04 amd64 AMI in `terraform.tfvars.example` still exists. Set `ami_id = null` to resolve Canonical's current AMI, then pin the planned ID for repeatable rebuilds.
- Encrypted local storage for Terraform state and plans, plus an encrypted off-device state backup. State contains both generated passwords. Do not upload state to the release bucket or commit state, tfvars, plans, or release ZIPs.

## Package and deploy

For the short path, run exactly one command from the repository root; each
helper shows its Terraform plan and requires a typed confirmation before the
apply:

```powershell
.\scripts\deploy-aws.ps1
.\scripts\destroy-aws.ps1
```

The deploy helper packages the current `main` commit, updates only the local
ignored `app_release_ref` in tfvars to that same SHA, and prints the public URL
after a successful apply. Both helpers use the existing
`infra/terraform/aws/terraform.tfvars` and local Terraform state. The AWS
provider enforces account `876982715945` and region `ap-south-2`. The destroy
helper permanently deletes the EBS data volume and its PostgreSQL database,
datasets, jobs, and artifacts. Take a snapshot and/or logical database backup
first if any of that data must be kept. The external PostgreSQL password
SecureString is not Terraform-managed and remains in SSM.

From `C:\Users\Lenovo\Desktop\Glassbox` in PowerShell, commit intended source changes and ensure `git status --short` is empty. Verify the account without printing credentials:

```powershell
$region = 'ap-south-2'
$account = (aws sts get-caller-identity --region $region --query Account --output text).Trim()
if ($account -ne '876982715945') { throw "Wrong AWS account: $account" }
$commit = (git rev-parse HEAD).Trim()
.\scripts\package-release.ps1 -Commit $commit
Copy-Item infra\terraform\aws\terraform.tfvars.example infra\terraform\aws\terraform.tfvars
# Edit terraform.tfvars: set app_release_ref to $commit; confirm AMI, AZ, and disk sizes.
Set-Location infra\terraform\aws
terraform fmt -check -recursive
terraform init
terraform validate
terraform plan -var-file=terraform.tfvars -out=deploy.tfplan
terraform show deploy.tfplan
terraform apply deploy.tfplan
```

Review the plan before apply. The archive marker, Compose overlay SHA, and `app_release_ref` must refer to the same immutable commit. The release script packages only committed files.

```powershell
terraform output -raw public_url
terraform output -raw invite_username
terraform output -raw invite_password  # sensitive: capture privately; never log
```

Share URL and invite credential privately. CloudFront distribution deployment can take several minutes. To rotate the invite password, replace `random_password.invite_password` in a reviewed Terraform plan. The generated password is in Terraform state; use disk encryption and backed-up local state.

## Operation and acceptance

```powershell
aws ssm start-session --region ap-south-2 --target (terraform output -raw instance_id)
```

On EC2: `sudo systemctl status glassbox-demo.service`, `sudo journalctl -u glassbox-demo.service -b --no-pager`, `sudo cat /var/log/glassbox-bootstrap.log`, and `sudo docker compose --profile web --project-name glassbox --env-file /run/glassbox/.env -f /opt/glassbox/source/compose.yaml -f /opt/glassbox/source/infra/terraform/aws/compose.aws.yaml ps`. Container logs are in CloudWatch log group `/glassbox-demo` with 14-day retention. `sudo systemctl restart glassbox-demo.service` retrieves the pinned release and restarts containers without formatting initialized EBS. Never use `cloud-init clean` as a repair command.

For a CloudFront 504, check `glassbox-demo.service` and container health before changing CloudFront. The AWS API and worker need `GLASSBOX_MEMORY_GB >= 2`; the host bootstrap probes NGINX on loopback port 4173 and the API on loopback port 8000. The overlay publishes these health ports on `127.0.0.1` while the CloudFront origin uses port 8080. Docker requires the API to join the non-internal edge bridge for its loopback host binding to work. The worker and PostgreSQL remain on internal networks. Do not open those health ports in the EC2 security group.

After a real apply, verify: 401 without invite credentials; 200 SPA with credentials; upload, profile, EDA, plan, and Decision Ledger through CloudFront; rejected >10 MiB/100,000 row/100 column inputs; rejected public training; API and frontend health; no direct access from an ordinary Internet address to port 8080 or any internal port; restart and persistence. Terraform validation and plan do **not** prove these live checks passed.

## Backup and destroy

Destroy permanently deletes Terraform-managed EC2, both EBS volumes (including PostgreSQL, datasets, jobs, artifacts and generated scripts), VPC, CloudFront, release objects/bucket, logs, IAM and Terraform-managed SSM origin token. Before teardown, stop writes and create a data EBS snapshot, wait for completion, and record its ID:

```powershell
$volume = terraform output -raw persistent_volume_id
aws ec2 create-snapshot --region ap-south-2 --volume-id $volume --description "Glassbox pre-destroy backup"
# Confirm snapshot completed before proceeding.
terraform plan -destroy -var-file=terraform.tfvars -out=destroy.tfplan
terraform show destroy.tfplan
terraform apply destroy.tfplan
```

An EBS snapshot is crash-consistent; for a logical PostgreSQL backup, use `pg_dump` through SSM first. Snapshots are outside this stack and keep billing until separately deleted. The separately created PostgreSQL SecureString survives destroy. Keep local state until deletion is verified, then archive or securely remove it.

## Cost and limits

At 730 hours/month: `t3.large` at about $0.0896/hour ≈ $65.41; 130 GiB gp3 at about $0.0912/GiB-month ≈ $11.86; one public IPv4 at $0.005/hour ≈ $3.65. Base is about **$81/month** or **$5.33 for 48 hours**, plus S3, CloudWatch, CloudFront requests/traffic, outbound transfer, snapshots and taxes. Actual pricing and usage may differ. CloudFront has a free usage allowance, but a busy demo may incur charges. Standard CPU-credit mode throttles sustained work after credits run out. Public limits are 10 MiB per upload, 100,000 rows, 100 columns, and one active job. The upload size cap still applies even when a dataset has fewer than 100,000 rows. Public training remains disabled pending a separate, tested execution isolation boundary.
