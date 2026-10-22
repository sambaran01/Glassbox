from pathlib import Path


def test_web_proxy_resolves_recreated_api_container_dynamically() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    nginx_config = (repository_root / "docker" / "nginx.conf").read_text(
        encoding="utf-8"
    )

    assert "resolver 127.0.0.11 ipv6=off valid=10s;" in nginx_config
    assert "set $api_upstream api:8000;" in nginx_config
    assert nginx_config.count("proxy_pass http://$api_upstream;") == 2
    assert "proxy_pass http://api:8000;" not in nginx_config


def test_aws_bootstrap_installs_verified_official_aws_cli_v2() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    bootstrap = (
        repository_root
        / "infra"
        / "terraform"
        / "aws"
        / "templates"
        / "user_data.sh.tftpl"
    ).read_text(encoding="utf-8")

    assert (
        "apt-get install -y --no-install-recommends ca-certificates curl gnupg unzip "
        "e2fsprogs util-linux" in bootstrap
    )
    assert all(
        "awscli" not in line.split()
        for line in bootstrap.splitlines()
        if line.startswith("apt-get install")
    )
    assert "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" in bootstrap
    assert "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip.sig" in bootstrap
    assert "FB5DB77FD5C118B80511ADA8A6310ACC4672475C" in bootstrap
    assert "--verify" in bootstrap
    assert (
        "--install-dir /usr/local/aws-cli --bin-dir /usr/local/bin --update"
        in bootstrap
    )
    assert "--install-dir /usr/local/aws-cli --bin-dir /usr/local/bin\n" in bootstrap
    assert (
        "docker-ce docker-ce-cli containerd.io docker-buildx-plugin "
        "docker-compose-plugin" in bootstrap
    )
    assert "systemctl enable --now containerd.service docker.service" in bootstrap
    assert "docker compose version" in bootstrap


def test_aws_bootstrap_retry_preserves_mounted_data_and_starts_docker() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    bootstrap = (
        repository_root
        / "infra"
        / "terraform"
        / "aws"
        / "templates"
        / "user_data.sh.tftpl"
    ).read_text(encoding="utf-8")

    assert "wipefs --no-act" in bootstrap
    assert "mkfs.ext4 -F" not in bootstrap
    assert "if mountpoint -q /mnt/glassbox" in bootstrap
    assert "findmnt" in bootstrap
    assert "systemctl enable --now containerd.service docker.service" in bootstrap


def test_aws_bootstrap_recovery_never_formats_or_reruns_cloud_init() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    recovery = (repository_root / "scripts" / "recover-aws-bootstrap.sh").read_text(
        encoding="utf-8"
    )

    assert "mkfs" not in recovery
    assert "cloud-init clean" not in recovery
    assert "Cached rendered EC2 user-data" in recovery
    assert (
        "Configured EBS volume appears blank. Recovery will not format it" in recovery
    )
    assert 'extract_block("/usr/local/sbin/glassbox-compose", "SCRIPT")' in recovery


def test_aws_bootstrap_recovery_checks_target_before_sending_ssm_command() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    recovery = (repository_root / "scripts" / "recover-aws-bootstrap.ps1").read_text(
        encoding="utf-8"
    )

    assert '"876982715945"' in recovery
    assert '"ap-south-2"' in recovery
    assert "Name=tag:Project,Values=Glassbox" in recovery
    assert "glassbox-demo-host" in recovery
    assert "sts get-caller-identity" in recovery
    assert "RECOVER $InstanceId" in recovery
    assert "ssm send-command" in recovery
    assert "--with-decryption" not in recovery


def test_public_aws_edge_requires_invite_and_origin_token() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    compose_overlay = (
        repository_root / "infra" / "terraform" / "aws" / "compose.aws.yaml"
    ).read_text(encoding="utf-8")
    nginx_site = (
        repository_root / "infra" / "terraform" / "aws" / "nginx-origin.conf"
    ).read_text(encoding="utf-8")
    gate = (
        repository_root
        / "infra"
        / "terraform"
        / "aws"
        / "templates"
        / "invite-gate.js.tftpl"
    ).read_text(encoding="utf-8")
    terraform = (repository_root / "infra" / "terraform" / "aws" / "main.tf").read_text(
        encoding="utf-8"
    )
    bootstrap = (
        repository_root
        / "infra"
        / "terraform"
        / "aws"
        / "templates"
        / "user_data.sh.tftpl"
    ).read_text(encoding="utf-8")

    assert "caddy:" not in compose_overlay
    assert "GLASSBOX_NGINX_ORIGIN_CONFIG" in compose_overlay
    assert '"127.0.0.1:4173:8080"' in compose_overlay
    api_section = compose_overlay.split("  api:\n", 1)[1].split("  worker:\n", 1)[0]
    assert "      - edge" in api_section
    assert "GLASSBOX_WEB_BIND_ADDRESS=0.0.0.0" in bootstrap
    assert 'GLASSBOX_API_PUBLIC_DEMO_MODE: "true"' in compose_overlay
    assert "mem_limit: 3g" in compose_overlay
    assert 'GLASSBOX_API_PUBLIC_DEMO_MAX_ROWS: "100000"' in compose_overlay
    assert 'GLASSBOX_API_PUBLIC_DEMO_MAX_COLUMNS: "100"' in compose_overlay
    assert compose_overlay.count('GLASSBOX_MEMORY_GB: "2"') == 2
    assert 'GLASSBOX_MEMORY_GB: "1"' not in compose_overlay
    assert "healthcheck:" in compose_overlay
    assert "docker.sock" not in compose_overlay
    assert "privileged:" not in compose_overlay
    assert "delete request.headers.authorization" in gate
    assert "statusCode: 401" in gate
    assert "X-Glassbox-Authenticated-User glassbox" in nginx_site
    assert "X-Glassbox-Expected-Origin https://$host" in nginx_site
    assert (
        nginx_site.count('if ($http_x_glassbox_origin_verify != "__ORIGIN_TOKEN__")')
        == 3
    )
    assert "kms:EncryptionContext:PARAMETER_ARN" in terraform
    assert "data.aws_ec2_managed_prefix_list.cloudfront.id" in terraform
    assert 'origin_protocol_policy = "http-only"' in terraform
    assert "viewer_protocol_policy" in terraform
    assert '"redirect-to-https"' in terraform


def test_public_aws_persistent_volumes_bind_to_the_encrypted_data_disk() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    compose_overlay = (
        repository_root / "infra" / "terraform" / "aws" / "compose.aws.yaml"
    ).read_text(encoding="utf-8")

    assert "device: /mnt/glassbox/postgres-data" in compose_overlay
    assert "device: /mnt/glassbox/glassbox-home" in compose_overlay
    assert "type: none" in compose_overlay


def test_public_origin_health_check_does_not_require_authentication() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    nginx_site = (
        repository_root / "infra" / "terraform" / "aws" / "nginx-origin.conf"
    ).read_text(encoding="utf-8")
    assert "location = /healthz {" in nginx_site
    assert 'return 200 "ok\\n";' in nginx_site


def test_release_overlay_is_packaged_from_the_exact_git_commit() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    package_script = (repository_root / "scripts" / "package-release.ps1").read_text(
        encoding="utf-8"
    )
    terraform = (repository_root / "infra" / "terraform" / "aws" / "main.tf").read_text(
        encoding="utf-8"
    )

    assert (
        'show "${resolvedCommit}:infra/terraform/aws/compose.aws.yaml"'
        in package_script
    )
    assert (
        'releaseMarkerPath = Join-Path $archiveDirectory "GLASSBOX_RELEASE_COMMIT"'
        in package_script
    )
    assert "source       = local.compose_overlay_path" in terraform
    assert "The deployment overlay must be packaged from the same commit" in terraform


def test_invite_secret_is_generated_and_only_digest_reaches_edge() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    terraform = (repository_root / "infra" / "terraform" / "aws" / "main.tf").read_text(
        encoding="utf-8"
    )
    assert 'resource "random_password" "invite_password"' in terraform
    assert (
        'sha256("Basic ${base64encode("glassbox:'
        '${random_password.invite_password.result}")}")' in terraform
    )
    assert 'resource "aws_ssm_parameter" "origin_token"' in terraform
    assert "custom_header {" in terraform
