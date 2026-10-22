data "aws_partition" "current" {}
data "aws_caller_identity" "current" {}
data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}
data "aws_ssm_parameter" "ubuntu_ami" {
  count = var.ami_id == null ? 1 : 0
  name  = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

locals {
  az                     = var.availability_zone
  account_id             = data.aws_caller_identity.current.account_id
  release_bucket         = "${var.name_prefix}-${local.account_id}-${var.aws_region}"
  release_param_name     = "/${var.name_prefix}/app-release-ref"
  overlay_param_name     = "/${var.name_prefix}/compose-overlay-sha256"
  origin_param_name      = "/${var.name_prefix}/origin-token"
  log_group_name         = "/${var.name_prefix}"
  release_object_key     = "releases/${var.app_release_ref}/glassbox-source.zip"
  release_marker_path    = "${dirname(local.release_archive)}/GLASSBOX_RELEASE_COMMIT"
  compose_overlay_path   = "${dirname(local.release_archive)}/compose.aws.yaml"
  compose_overlay_sha256 = filesha256(local.compose_overlay_path)
  compose_overlay_key    = "deployment/${var.app_release_ref}/${local.compose_overlay_sha256}/compose.aws.yaml"
  release_archive        = startswith(var.app_release_archive, "/") || can(regex("^[A-Za-z]:", var.app_release_archive)) ? var.app_release_archive : "${path.root}/${var.app_release_archive}"
  ubuntu_ami_id          = var.ami_id == null ? data.aws_ssm_parameter.ubuntu_ami[0].value : var.ami_id
  release_ref_arn        = "arn:${data.aws_partition.current.partition}:ssm:${var.aws_region}:${local.account_id}:parameter${aws_ssm_parameter.app_release_ref.name}"
  overlay_ref_arn        = "arn:${data.aws_partition.current.partition}:ssm:${var.aws_region}:${local.account_id}:parameter${aws_ssm_parameter.compose_overlay_ref.name}"
  origin_param_arn       = "arn:${data.aws_partition.current.partition}:ssm:${var.aws_region}:${local.account_id}:parameter${aws_ssm_parameter.origin_token.name}"
  db_password_arn        = "arn:${data.aws_partition.current.partition}:ssm:${var.aws_region}:${local.account_id}:parameter${var.db_password_parameter_name}"
}

data "aws_kms_alias" "ssm" {
  name = "alias/aws/ssm"
}

resource "aws_vpc" "demo" {
  #checkov:skip=CKV2_AWS_11:Flow logs are deferred for this low-cost single-instance demo; CloudWatch retains application logs and no inbound traffic is permitted.
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
}

resource "aws_internet_gateway" "demo" {
  vpc_id = aws_vpc.demo.id
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.demo.id
  cidr_block              = "10.42.1.0/24"
  availability_zone       = local.az
  map_public_ip_on_launch = false
}

resource "aws_default_security_group" "default" {
  vpc_id = aws_vpc.demo.id

  ingress = []
  egress  = []
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.demo.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.demo.id
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.demo.id
  service_name      = "com.amazonaws.${var.aws_region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.public.id]
}

resource "aws_security_group" "instance" {
  name        = "${var.name_prefix}-instance"
  description = "HTTP origin access only from the AWS CloudFront origin-facing prefix list; SSM administration."
  vpc_id      = aws_vpc.demo.id

  ingress {
    description     = "CloudFront origin-facing network only; NGINX also verifies the distribution token."
    from_port       = 8080
    to_port         = 8080
    protocol        = "tcp"
    prefix_list_ids = [data.aws_ec2_managed_prefix_list.cloudfront.id]
  }

  egress {
    description = "TLS to AWS SSM, CloudWatch Logs, Docker Hub, Ubuntu packages, and release sources."
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    description = "HTTP for Ubuntu package repositories used during initial host bootstrap and image builds."
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_iam_role" "instance" {
  name = "${var.name_prefix}-instance"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.instance.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "runtime" {
  name = "${var.name_prefix}-runtime"
  role = aws_iam_role.instance.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ReadPinnedReleaseArchive"
        Effect = "Allow"
        Action = ["s3:GetObject"]
        Resource = [
          aws_s3_object.release.arn,
          aws_s3_object.compose_overlay.arn,
        ]
      },
      {
        Sid    = "ReadDeploymentParameters"
        Effect = "Allow"
        Action = ["ssm:GetParameter"]
        Resource = [
          local.db_password_arn,
          local.release_ref_arn,
          local.overlay_ref_arn,
          local.origin_param_arn,
        ]
      },
      {
        Sid      = "DecryptGlassboxDemoSecretsThroughParameterStore"
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = data.aws_kms_alias.ssm.target_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "ssm.${var.aws_region}.amazonaws.com"
          }
          ArnEquals = {
            "kms:EncryptionContext:PARAMETER_ARN" = [
              local.db_password_arn,
              local.origin_param_arn,
            ]
          }
        }
      },
      {
        Sid      = "WriteContainerLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.containers.arn}:log-stream:*"
      },
      {
        Sid      = "DescribeContainerLogStreams"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogStreams"]
        Resource = aws_cloudwatch_log_group.containers.arn
      },
    ]
  })
}

resource "aws_iam_instance_profile" "instance" {
  name = "${var.name_prefix}-instance"
  role = aws_iam_role.instance.name
}

resource "aws_s3_bucket" "release" {
  #checkov:skip=CKV2_AWS_62:Release archives are read by one EC2 role; there is no event consumer to notify.
  #checkov:skip=CKV_AWS_18:This private source-only bucket has no application or user data; request audit is outside the low-cost demo scope.
  #checkov:skip=CKV_AWS_144:Cross-region replication is deferred for this single-region source-only demo.
  #checkov:skip=CKV_AWS_145:SSE-S3 AES-256 default encryption is sufficient for reproducible source archives without a billed customer KMS key.
  bucket        = local.release_bucket
  force_destroy = true
}

resource "aws_s3_bucket_versioning" "release" {
  bucket = aws_s3_bucket.release.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "release" {
  #checkov:skip=CKV_AWS_300:This lifecycle rule explicitly aborts incomplete multipart uploads after seven days; Checkov does not recognize this current aws_s3_bucket_lifecycle_configuration resource.
  bucket = aws_s3_bucket.release.id

  rule {
    id     = "expire-old-release-versions"
    status = "Enabled"

    filter {
      prefix = "releases/"
    }

    noncurrent_version_expiration {
      noncurrent_days = 90
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  rule {
    id     = "expire-old-deployment-overlay-versions"
    status = "Enabled"

    filter {
      prefix = "deployment/"
    }

    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }

  depends_on = [aws_s3_bucket_versioning.release]
}

resource "aws_s3_bucket_public_access_block" "release" {
  bucket                  = aws_s3_bucket.release.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "release" {
  bucket = aws_s3_bucket.release.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "release" {
  bucket = aws_s3_bucket.release.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "release" {
  bucket = aws_s3_bucket.release.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.release.arn,
        "${aws_s3_bucket.release.arn}/*",
      ]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })

  depends_on = [aws_s3_bucket_public_access_block.release]
}

resource "aws_s3_object" "release" {
  bucket       = aws_s3_bucket.release.id
  key          = local.release_object_key
  source       = local.release_archive
  source_hash  = filebase64sha256(local.release_archive)
  content_type = "application/zip"
  etag         = filemd5(local.release_archive)

  lifecycle {
    precondition {
      condition     = try(trimspace(file(local.release_marker_path)) == var.app_release_ref, false)
      error_message = "The release ZIP marker must match app_release_ref; recreate it with scripts/package-release.ps1 from that exact commit."
    }
  }

  depends_on = [
    aws_s3_bucket_public_access_block.release,
    aws_s3_bucket_ownership_controls.release,
    aws_s3_bucket_server_side_encryption_configuration.release,
    aws_s3_bucket_policy.release,
    aws_s3_bucket_versioning.release,
  ]
}

resource "aws_s3_object" "compose_overlay" {
  bucket       = aws_s3_bucket.release.id
  key          = local.compose_overlay_key
  source       = local.compose_overlay_path
  source_hash  = filebase64sha256(local.compose_overlay_path)
  content_type = "text/yaml"
  etag         = filemd5(local.compose_overlay_path)

  lifecycle {
    precondition {
      condition     = try(trimspace(file(local.release_marker_path)) == var.app_release_ref, false)
      error_message = "The deployment overlay must be packaged from the same commit as app_release_ref."
    }
  }

  depends_on = [
    aws_s3_bucket_public_access_block.release,
    aws_s3_bucket_ownership_controls.release,
    aws_s3_bucket_server_side_encryption_configuration.release,
    aws_s3_bucket_policy.release,
    aws_s3_bucket_versioning.release,
  ]
}

resource "aws_ssm_parameter" "app_release_ref" {
  #checkov:skip=CKV2_AWS_34:This non-secret String contains only the immutable source commit SHA; the database password is a separate SecureString.
  name        = local.release_param_name
  description = "Immutable Glassbox source archive commit deployed by Terraform."
  type        = "String"
  tier        = "Standard"
  value       = var.app_release_ref
  overwrite   = true

  depends_on = [
    aws_s3_object.release,
    aws_s3_object.compose_overlay,
  ]
}

resource "aws_ssm_parameter" "compose_overlay_ref" {
  #checkov:skip=CKV2_AWS_34:This standard String contains only the reviewed Compose overlay SHA-256, not a secret.
  name        = local.overlay_param_name
  description = "SHA-256 of the reviewed Compose overlay for the selected app release."
  type        = "String"
  tier        = "Standard"
  value       = local.compose_overlay_sha256
  overwrite   = true

  depends_on = [
    aws_s3_object.release,
    aws_s3_object.compose_overlay,
  ]
}

resource "random_password" "origin_token" {
  length  = 64
  special = false
}

resource "random_password" "invite_password" {
  length  = 40
  special = false
}

resource "aws_ssm_parameter" "origin_token" {
  #checkov:skip=CKV_AWS_337:The AWS-managed aws/ssm key encrypts this short-lived origin token without a billed customer-managed KMS key.
  name        = local.origin_param_name
  description = "CloudFront to Glassbox origin authentication token."
  type        = "SecureString"
  tier        = "Standard"
  value       = random_password.origin_token.result
}

resource "aws_cloudwatch_log_group" "containers" {
  #checkov:skip=CKV_AWS_158:Uses the CloudWatch Logs service-managed encryption key; a customer KMS key adds fixed monthly cost for this small demo log group.
  #checkov:skip=CKV_AWS_338:Fourteen-day retention bounds log storage cost for a restricted demonstration; longer retention is an explicit operator choice.
  name              = local.log_group_name
  retention_in_days = var.log_retention_days
}

resource "aws_ebs_volume" "data" {
  #checkov:skip=CKV_AWS_189:Encrypted gp3 uses the AWS-managed EBS KMS key; a customer-managed key is unnecessary for this single-user demo and adds recurring cost.
  availability_zone = local.az
  size              = var.data_volume_size_gib
  type              = "gp3"
  encrypted         = true

  tags = {
    Name = "${var.name_prefix}-persistent-data"
    Data = "PostgreSQL, datasets, jobs, artifacts, and generated code"
  }
}

resource "aws_instance" "demo" {
  #checkov:skip=CKV_AWS_88:A public IPv4 supplies low-cost host egress without NAT; ingress is restricted to CloudFront origin-facing IPs and an origin token.
  #checkov:skip=CKV_AWS_126:Detailed per-instance monitoring adds recurring charges; basic metrics, Compose health checks, and CloudWatch application logs are sufficient for this demo.
  ami                         = local.ubuntu_ami_id
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public.id
  vpc_security_group_ids      = [aws_security_group.instance.id]
  iam_instance_profile        = aws_iam_instance_profile.instance.name
  associate_public_ip_address = true
  monitoring                  = false
  ebs_optimized               = true
  user_data_replace_on_change = true

  credit_specification {
    cpu_credits = "standard"
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_size_gib
    encrypted             = true
    delete_on_termination = true
  }

  volume_tags = {
    Name = "${var.name_prefix}-root"
    Data = "Operating system and disposable container image layers"
  }

  user_data = templatefile("${path.module}/templates/user_data.sh.tftpl", {
    aws_region                     = var.aws_region
    aws_cli_public_key             = file("${path.module}/templates/aws-cli-signing-key.asc")
    release_bucket                 = aws_s3_bucket.release.bucket
    compose_overlay_parameter_name = aws_ssm_parameter.compose_overlay_ref.name
    db_password_parameter_name     = var.db_password_parameter_name
    origin_token_parameter_name    = aws_ssm_parameter.origin_token.name
    release_parameter_name         = aws_ssm_parameter.app_release_ref.name
    data_volume_id                 = aws_ebs_volume.data.id
    log_group                      = aws_cloudwatch_log_group.containers.name
  })

  tags = {
    Name    = "${var.name_prefix}-host"
    Project = "Glassbox"
  }

  depends_on = [
    aws_iam_role_policy_attachment.ssm_core,
    aws_iam_role_policy.runtime,
    aws_s3_object.release,
    aws_s3_object.compose_overlay,
    aws_vpc_endpoint.s3,
    aws_ssm_parameter.origin_token,
  ]
}

resource "aws_eip" "demo" {
  domain = "vpc"

  tags = {
    Name = "${var.name_prefix}-public-ip"
  }
}

resource "aws_eip_association" "demo" {
  allocation_id = aws_eip.demo.id
  instance_id   = aws_instance.demo.id
}

resource "aws_volume_attachment" "data" {
  device_name = "/dev/sdf"
  volume_id   = aws_ebs_volume.data.id
  instance_id = aws_instance.demo.id
}

data "aws_instance" "origin" {
  instance_id = aws_instance.demo.id
  depends_on  = [aws_eip_association.demo]
}

resource "aws_cloudfront_function" "invite_gate" {
  name    = "${var.name_prefix}-invite-gate"
  runtime = "cloudfront-js-2.0"
  publish = true
  code = templatefile("${path.module}/templates/invite-gate.js.tftpl", {
    invite_digest = sha256("Basic ${base64encode("glassbox:${random_password.invite_password.result}")}")
  })
}

resource "aws_cloudfront_cache_policy" "no_cache" {
  name        = "${var.name_prefix}-no-cache"
  default_ttl = 0
  max_ttl     = 0
  min_ttl     = 0
  parameters_in_cache_key_and_forwarded_to_origin {
    cookies_config { cookie_behavior = "none" }
    headers_config { header_behavior = "none" }
    query_strings_config { query_string_behavior = "none" }
    enable_accept_encoding_gzip   = true
    enable_accept_encoding_brotli = true
  }
}

resource "aws_cloudfront_origin_request_policy" "viewer" {
  name = "${var.name_prefix}-viewer-request"
  cookies_config { cookie_behavior = "all" }
  headers_config { header_behavior = "allViewer" }
  query_strings_config { query_string_behavior = "all" }
}

resource "aws_cloudfront_response_headers_policy" "security" {
  #checkov:skip=CKV_AWS_259:One-year HSTS is enabled; preload is intentionally false because the AWS-generated cloudfront.net hostname is not owned or preloadable.
  name = "${var.name_prefix}-security-headers"
  security_headers_config {
    content_type_options { override = true }
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "no-referrer"
      override        = true
    }
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = false
      override                   = true
    }
  }
}

resource "aws_cloudfront_distribution" "demo" {
  #checkov:skip=CKV_AWS_86:Application/container logs are in CloudWatch; CloudFront access logs add a separately managed S3 log bucket and request PII retention outside this small demo scope.
  #checkov:skip=CKV_AWS_310:There is one EC2 origin by design; origin failover would require a second billable host and replicated state.
  #checkov:skip=CKV_AWS_374:Invitees may be in different countries; authentication is enforced at the viewer-request edge function.
  #checkov:skip=CKV_AWS_174:The AWS default cloudfront.net certificate is required without a custom domain; its TLS policy is AWS-managed.
  #checkov:skip=CKV_AWS_68:AWS WAF adds fixed monthly cost; the high-entropy invite gate and bounded API policy are the chosen small-demo controls.
  #checkov:skip=CKV2_AWS_42:The owner has no domain; the AWS default CloudFront certificate provides viewer HTTPS.
  #checkov:skip=CKV2_AWS_47:No WAF ACL is deployed because its fixed monthly fee is outside the demo cost target.
  enabled             = true
  is_ipv6_enabled     = true
  comment             = "Glassbox invited single-workspace demo"
  price_class         = "PriceClass_200"
  wait_for_deployment = true
  default_root_object = "index.html"

  origin {
    domain_name = data.aws_instance.origin.public_dns
    origin_id   = "glassbox-ec2"
    custom_header {
      name  = "X-Glassbox-Origin-Verify"
      value = random_password.origin_token.result
    }
    custom_origin_config {
      http_port              = 8080
      https_port             = 443
      origin_protocol_policy = "http-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60
    }
  }

  default_cache_behavior {
    target_origin_id           = "glassbox-ec2"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = aws_cloudfront_cache_policy.no_cache.id
    origin_request_policy_id   = aws_cloudfront_origin_request_policy.viewer.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.invite_gate.arn
    }
  }

  restrictions {
    geo_restriction { restriction_type = "none" }
  }
  viewer_certificate { cloudfront_default_certificate = true }
}
