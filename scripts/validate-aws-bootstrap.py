"""Render and syntax-check the EC2 bootstrap plus its embedded Compose helper."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def main() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    template_path = (
        repository_root
        / "infra"
        / "terraform"
        / "aws"
        / "templates"
        / "user_data.sh.tftpl"
    )
    template = template_path.read_text(encoding="utf-8")
    values = {
        "aws_cli_public_key": "-----BEGIN PGP PUBLIC KEY BLOCK-----\nvalidation-only\n",
        "aws_region": "ap-south-2",
        "compose_overlay_parameter_name": "/glassbox-demo/compose-overlay-sha256",
        "data_volume_id": "vol-0123456789abcdef0",
        "db_password_parameter_name": "/glassbox-demo/postgres-password",
        "origin_token_parameter_name": "/glassbox-demo/origin-token",
        "log_group": "/glassbox-demo",
        "release_bucket": "glassbox-validation-only",
        "release_parameter_name": "/glassbox-demo/app-release-ref",
    }
    rendered = re.sub(
        r"(?<!\$)\$\{([A-Za-z_][A-Za-z0-9_]*)\}",
        lambda match: values[match.group(1)],
        template,
    )
    if re.search(r"(?<!\$)\$\{[A-Za-z_][A-Za-z0-9_]*\}", rendered):
        raise SystemExit("Bootstrap template has an unresolved Terraform variable.")

    helper = re.search(
        r"(?ms)^cat > /usr/local/sbin/glassbox-compose <<'SCRIPT'\n(.*?)^SCRIPT$",
        rendered,
    )
    if helper is None:
        raise SystemExit("Bootstrap is missing its embedded glassbox-compose helper.")

    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    bash = os.environ.get("BASH") or (
        str(git_bash) if os.name == "nt" and git_bash.exists() else shutil.which("bash")
    )
    if not bash:
        raise SystemExit("Bash is required to syntax-check the EC2 bootstrap.")

    with tempfile.TemporaryDirectory(prefix="glassbox-bootstrap-check-") as temp_dir:
        root = Path(temp_dir)
        bootstrap_path = root / "user-data.sh"
        helper_path = root / "glassbox-compose"
        bootstrap_path.write_text(rendered, encoding="utf-8")
        helper_path.write_text(helper.group(1), encoding="utf-8")
        for path in (bootstrap_path, helper_path):
            subprocess.run([bash, "-n", str(path)], check=True)

    print("Rendered EC2 bootstrap and embedded Compose helper pass bash -n.")


if __name__ == "__main__":
    main()
