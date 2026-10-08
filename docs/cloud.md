# Cloud Mapping (milestone M7)

Nothing in the core imports AWS SDKs. Only storage and queue adapters do.

| Local | AWS |
|---|---|
| Local filesystem | S3 |
| SQLite / local PostgreSQL | RDS PostgreSQL |
| SQLite queue / Redis | SQS |
| Subprocess runner | ECS/Fargate tasks (same `glassbox.worker` entrypoint) |
| structlog + psutil | CloudWatch Logs and metrics |
| `.env` | Secrets Manager |
| Docker Compose | ECR + ECS services behind ALB in a VPC with IAM roles |

Infrastructure is defined with Terraform in `terraform/`. Defer AWS Batch, EKS, Step Functions and SageMaker until an ADR shows a concrete need.
