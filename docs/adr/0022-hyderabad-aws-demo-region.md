# ADR-0022: Use ap-south-2 and the compatible T3 instance for the AWS demonstration

- Status: Accepted
- Date: 2026-10-22

## Context

ADR-0021 selected a single-host EC2 deployment for Glassbox's existing Compose
runtime. The initial example used `us-east-1` and `t3a.large`. The deployment
target is now the AWS Asia Pacific (Hyderabad) region, `ap-south-2`; EC2's
region-specific API reports `t3a.large` as invalid there, while `t3.large` is
offered in all three available AZs in the verified account.

The application needs a compatible x86_64 host with at least 2 vCPU and 8 GiB
RAM. The live account reports a 16-vCPU On-Demand Standard quota, no pending or
running instances, and an available Canonical Ubuntu 24.04 amd64 AMI in
`ap-south-2`.

## Decision

Keep the existing one-host Compose architecture and move its default region to
`ap-south-2`. Use `t3.large` (2 x86_64 vCPU, 8 GiB) in `ap-south-2a` / zone ID
`aps2-az1` in the verified account. Pin the current Canonical Ubuntu 24.04
amd64 AMI `ami-08ba72c10f98c925f` in the example tfvars. Re-resolve and review
the region-specific AMI and AZ before using a different account or recreating
the host.

Set T3 CPU credit mode to `standard` to avoid Unlimited surplus-credit fees.
The host earns 36 credits per hour and has a 30% CPU baseline; sustained CPU
work may be throttled after earned credits are spent. Keep the existing single
worker and 2 GiB admission budget, and measure jobs before increasing it.

The release SHA is pinned to the verified main application commit
`cafe66aee9ace5465c7dc859e23e4b64ff2e2253`. The DB secret helper targets
Hyderabad by default, verifies the expected account, refuses an existing
parameter, and submits `Overwrite=false` so a race cannot replace it.

## Alternatives considered

- **Keep `us-east-1` and `t3a.large`:** region does not meet the requested
  locality. The previous AMI, AZ, instance price, and gp3 rate cannot be reused
  for Hyderabad.
- **Use `t3a.large` in Hyderabad:** rejected because the account's EC2 API
  returned `InvalidInstanceType`; the available offer is `t3.large`.
- **Use a non-burstable 2-vCPU/8-GiB x86 instance:** avoids burst-credit
  throttling but costs more for this small, low-concurrency demonstration.

## Consequences

- The deployment remains a restricted single-user demonstration with the
  single-AZ, authentication, generated-code isolation, and backup limitations
  recorded in ADR-0021.
- At the 2026-10-22 AWS Price List API rates, the configured EC2, 130 GiB gp3,
  public IPv4, and 1 GB of CloudWatch logs are approximately $81.61/month and
  $6.00 for 48 hours. These estimates exclude tax, unusual egress, snapshots,
  and support; check the current Hyderabad rates before applying.
- The verified account's current default region already matches Hyderabad.
  Terraform and operator commands still specify `ap-south-2` explicitly.
- The account's AZ names are account-specific; the `ap-south-2a` mapping to
  `aps2-az1` must not be assumed for another account.
