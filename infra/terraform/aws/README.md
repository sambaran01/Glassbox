# Glassbox AWS deployment

This Terraform root deploys Glassbox on one Ubuntu 24.04 EC2 instance with
Docker Compose. PostgreSQL, FastAPI, the worker, the React frontend, and Caddy
retain the repository's current service contracts. No Terraform command in CI
creates AWS resources.

Read the [AWS deployment and public-demo runbook](../../../docs/deployment/aws.md)
before planning or applying. It covers trusted invites, security limitations,
costs, backups, smoke testing, and teardown.

## Prerequisites

- Terraform 1.16.5 (configuration supports Terraform 1.8+ before 2.0).
- AWS CLI v2 authenticated to the intended AWS account.
- Docker Desktop / Docker Engine with Compose v2, Git, and PowerShell 7.
- AWS Session Manager plugin for operator connections.
- A pre-existing SSM `SecureString` database password named by
  `db_password_parameter_name` (default `/glassbox-demo/postgres-password`).
- A pre-existing SSM `SecureString` Caddy allowlist named by
  `demo_auth_parameter_name` (default `/glassbox-demo/caddy-users`). Create it
  with `scripts/create-aws-demo-auth.ps1`; each line contains an invite name
  and a bcrypt hash. Terraform never reads the value.
- A real DNS hostname for public HTTPS. The first deployment may omit it and
  stay loopback-only until DNS is pointed at the allocated Elastic IP.

## Package and validate

From the repository root in PowerShell, verify account/region, package one
immutable commit (including its matching Compose overlay), then set the printed
SHA in a private `terraform.tfvars` file:

```powershell
$region = "ap-south-2"
$expectedAccountId = "876982715945"
$account = (aws sts get-caller-identity --region $region --query Account --output text).Trim()
if ($account -ne $expectedAccountId) { throw "Wrong AWS account." }
git status --short
$release = .\scripts\package-release.ps1 -Commit HEAD
```

Copy `terraform.tfvars.example` to the ignored `terraform.tfvars`, set
`app_release_ref` to the exact 40-character commit printed by the script, and
confirm the AMI/AZ for the account. Do not put credentials in tfvars.

```powershell
terraform -chdir=infra/terraform/aws fmt -check -recursive
terraform -chdir=infra/terraform/aws init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/terraform/aws validate
```

The first plan defaults to `domain_name = ""`. This intentionally creates no
public security-group ingress and configures Caddy on host loopback only:

```powershell
terraform -chdir=infra/terraform/aws plan -input=false `
  -var-file terraform.tfvars -out .build/glassbox.tfplan
terraform -chdir=infra/terraform/aws show .build/glassbox.tfplan
```

Review all resources, account, AMI, AZ, EIP, exact release objects, IAM policy,
empty ingress rules, and EBS encryption/size. Apply only after human review:

```powershell
terraform -chdir=infra/terraform/aws apply .build/glassbox.tfplan
```

Terraform uses local state. Keep `terraform.tfstate`, its backups, saved plans,
and `terraform.tfvars` out of Git and on an encrypted operator device. The
state and plans contain infrastructure identifiers and rendered user-data,
but do not contain the SecureString values: Terraform does not read either
secret. Keep encrypted backups of the state after successful applies; never
put them in the release S3 bucket.

## Enable public HTTPS after the first apply

The first apply returns `elastic_ip` while leaving the host private to SSM.
Create a DNS A record for the desired hostname pointing to that Elastic IP,
then set `domain_name` to the same hostname in `terraform.tfvars`. Plan and
apply the SG/SSM hostname change, then restart the Compose service over SSM so
Caddy reads the new hostname and obtains a certificate:

```powershell
terraform -chdir=infra/terraform/aws plan -input=false `
  -var-file terraform.tfvars -out .build/glassbox-domain.tfplan
terraform -chdir=infra/terraform/aws show .build/glassbox-domain.tfplan
terraform -chdir=infra/terraform/aws apply .build/glassbox-domain.tfplan
aws ssm start-session --region ap-south-2 --target (terraform -chdir=infra/terraform/aws output -raw instance_id)
```

In the SSM shell, run `sudo systemctl restart glassbox-demo.service` and wait
for Caddy's health check and certificate issuance. Do not publish the URL to
testers until a real DNS A record resolves to the EIP and HTTPS is verified.
The domainless option is HTTP over a local SSM port-forward only; no public
trusted certificate is claimed for an EC2 IP address.

## Teardown

Back up PostgreSQL and Glassbox data first. Destroying the stack deletes the
EC2 host, the separately managed 100 GiB data EBS volume, release bucket and
objects, log group, and Terraform-managed standard parameters. The external DB
and Caddy SecureStrings are not Terraform-managed and remain in Parameter
Store. Review every action before applying a destroy plan:

```powershell
terraform -chdir=infra/terraform/aws plan -destroy -out .build/glassbox-destroy.tfplan
terraform -chdir=infra/terraform/aws show .build/glassbox-destroy.tfplan
terraform -chdir=infra/terraform/aws apply .build/glassbox-destroy.tfplan
```

Keep local state until AWS deletion is verified. Check snapshots, Elastic IPs,
and manually created resources separately; Terraform cannot delete resources
that are not in its state.
