# ADR-0021: Single-host AWS demonstration for the current Compose runtime

- Status: Accepted
- Date: 2026-10-22

The private-only ingress and single-operator access decision recorded here is
superseded by [ADR-0023](0023-public-invited-aws-demo.md). The one-host Compose
topology and shared-storage constraints remain applicable.

The single-host architecture decision remains current. The original `us-east-1`
region, `t3a.large` instance, and cost details were superseded by
[ADR-0022](0022-hyderabad-aws-demo-region.md).

## Context

The current API, worker, PostgreSQL queue, and React frontend are deployed by a
single Compose project. The API and worker must use the same local Glassbox
home for SQLite metadata and filesystem coordination; PostgreSQL does not
provide a distributed lock for those artifacts. The service has no user
authentication, and generated training code runs in monitored subprocesses
rather than an OS sandbox. The initial AWS deployment must preserve these
contracts and must not suggest public multi-user safety.

The M7 roadmap previously named ECS/Fargate, RDS, S3, and CloudWatch as its
cloud scope. The application does not yet have the multi-host metadata/storage
contract required to move its existing runtime to those services safely.

## Decision

Use one Ubuntu EC2 instance running the repository's existing Compose
services. Keep PostgreSQL, the API, one worker, and the static web service on
the same host. Persist the existing PostgreSQL and Glassbox home volumes on a
separate encrypted gp3 EBS volume. Restrict all operator access to SSM Session
Manager port forwarding and administrative sessions; create no inbound
security-group rules. Store a pinned app source archive and the Terraform-
reviewed Compose overlay in a private S3 bucket to bootstrap deployment of the
private repository. Keep app datasets and model artifacts on the existing
Glassbox home volume.

The initial default was `t3a.large`; [ADR-0022](0022-hyderabad-aws-demo-region.md)
supersedes it with Hyderabad-compatible `t3.large`. Keep one worker, the current
2 GiB Glassbox memory budget, and bounded service container memory. Use an EC2 IAM role for SSM,
CloudWatch logging, the exact release and overlay objects, and exact SSM
parameters. Keep the database password in a pre-created SSM SecureString and out of Terraform
state. Configure the Compose overlay with an internal service network,
no-new-privileges, capability drops for API/worker/web, and CloudWatch logs.

## Alternatives considered

- **ECS Fargate with RDS and EFS:** better managed task replacement and
  independent service scaling, but requires multi-host-safe Glassbox metadata,
  storage and coordination contracts, database migration, image/deployment
  pipeline, and additional network services. The idle bill is materially
  higher for the always-on API and worker.
- **ECS on EC2:** retains a host but adds cluster and task scheduling
  complexity, without removing the shared-local-storage constraint or the
  single-host availability limit.
- **Public load balancer or open browser endpoint:** rejected because there is
  no application authentication or untrusted generated-code sandbox.
- **RDS, SQS, or S3 app artifact storage now:** rejected because silently
  replacing the existing queue and storage runtime would be incompatible with
  the current Compose workflows.

## Consequences

- Existing application behavior remains on its supported same-host topology;
  the deployment does not claim multi-host support.
- EC2, gp3 storage, public IPv4, and CloudWatch logs cost about $69.50/month
  under the `us-east-1`, 730-hour assumptions in
  [AWS deployment architecture](../deployment/aws.md).
- A public IP is used for host egress because no NAT gateway is provisioned.
  The instance is not inbound reachable through the security group, and
  operator access uses SSM.
- Generated code has memory/time watchdogs and no runtime container internet
  egress, but still shares the worker's OS/container boundary and host disk.
  The system remains for a restricted trusted single operator only.
- EBS persistence survives EC2 replacement in its AZ but is not a backup.
  Cross-AZ failover and snapshot restoration are manual and unverified.
- M7's cloud acceptance is limited to the single-host architecture. A future
  ECS/RDS/S3 architecture requires explicit multi-host coordination, worker
  isolation, authentication/authorization, and resource-control verification.
