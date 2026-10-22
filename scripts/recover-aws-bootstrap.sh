#!/usr/bin/env bash
set -Eeuo pipefail

USER_DATA_FILE=/var/lib/cloud/instance/user-data.txt
[[ -r "$USER_DATA_FILE" ]] || { echo 'Cached rendered EC2 user-data is unavailable; refusing recovery.' >&2; exit 1; }

user_data_value() {
  local name="$1"
  awk -F "'" -v prefix="${name}=" 'index($0, prefix) == 1 { print $2; exit }' "$USER_DATA_FILE"
}

DATA_VOLUME_ID="$(user_data_value DATA_VOLUME_ID)"
AWS_REGION="$(user_data_value AWS_REGION)"
RELEASE_BUCKET="$(user_data_value RELEASE_BUCKET)"
COMPOSE_OVERLAY_PARAMETER="$(user_data_value COMPOSE_OVERLAY_PARAMETER)"
DB_PASSWORD_PARAMETER="$(user_data_value DB_PASSWORD_PARAMETER)"
RELEASE_PARAMETER="$(user_data_value RELEASE_PARAMETER)"
LOG_GROUP="$(user_data_value LOG_GROUP)"

[[ "$DATA_VOLUME_ID" =~ ^vol-[0-9a-f]+$ ]] || { echo 'Could not verify the configured EBS volume ID; refusing recovery.' >&2; exit 1; }
[[ "$AWS_REGION" == ap-south-2 ]] || { echo 'Cached user-data is not configured for ap-south-2; refusing recovery.' >&2; exit 1; }
[[ "$DB_PASSWORD_PARAMETER" == /glassbox-demo/postgres-password ]] || { echo 'Unexpected DB parameter name; refusing recovery.' >&2; exit 1; }
[[ -n "$RELEASE_BUCKET" && -n "$COMPOSE_OVERLAY_PARAMETER" && -n "$RELEASE_PARAMETER" && -n "$LOG_GROUP" ]] || {
  echo 'Required rendered deployment settings are missing; refusing recovery.' >&2
  exit 1
}

. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]] || { echo 'Recovery requires Ubuntu 24.04.' >&2; exit 1; }
[[ "$(dpkg --print-architecture)" == amd64 ]] || { echo 'Recovery requires an amd64 instance.' >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl gnupg unzip e2fsprogs util-linux

AWS_CLI_TMP="$(mktemp -d -t glassbox-awscli-recovery.XXXXXX)"
cleanup_aws_cli_tmp() {
  rm -rf -- "$AWS_CLI_TMP"
}
trap cleanup_aws_cli_tmp EXIT
if ! /usr/local/bin/aws --version 2>/dev/null | grep -q '^aws-cli/2\.'; then
  install -d -m 0700 "$AWS_CLI_TMP/gnupg"
  printf '%s' '__AWS_CLI_SIGNING_KEY_BASE64__' | base64 --decode > "$AWS_CLI_TMP/aws-cli-public-key.asc"
  fingerprint="$(gpg --batch --with-colons --show-keys "$AWS_CLI_TMP/aws-cli-public-key.asc" | awk -F: '$1 == "fpr" { print $10; exit }')"
  [[ "$fingerprint" == FB5DB77FD5C118B80511ADA8A6310ACC4672475C ]] || {
    echo 'AWS CLI signing key fingerprint did not match the pinned AWS key.' >&2
    exit 1
  }
  export GNUPGHOME="$AWS_CLI_TMP/gnupg"
  gpg --batch --import "$AWS_CLI_TMP/aws-cli-public-key.asc" >/dev/null
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --tlsv1.2 \
    https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip \
    --output "$AWS_CLI_TMP/awscliv2.zip"
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --tlsv1.2 \
    https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip.sig \
    --output "$AWS_CLI_TMP/awscliv2.zip.sig"
  gpg --batch --verify "$AWS_CLI_TMP/awscliv2.zip.sig" "$AWS_CLI_TMP/awscliv2.zip"
  unzip -q "$AWS_CLI_TMP/awscliv2.zip" -d "$AWS_CLI_TMP"
  if [[ -d /usr/local/aws-cli ]]; then
    "$AWS_CLI_TMP/aws/install" --install-dir /usr/local/aws-cli --bin-dir /usr/local/bin --update
  else
    "$AWS_CLI_TMP/aws/install" --install-dir /usr/local/aws-cli --bin-dir /usr/local/bin
  fi
fi
/usr/local/bin/aws --version | grep -q '^aws-cli/2\.' || { echo 'AWS CLI v2 installation failed.' >&2; exit 1; }

install -m 0755 -d /etc/apt/keyrings
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --tlsv1.2 \
  https://download.docker.com/linux/ubuntu/gpg --output /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
UBUNTU_CODENAME="${UBUNTU_CODENAME:-$VERSION_CODENAME}"
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' \
  "$(dpkg --print-architecture)" "$UBUNTU_CODENAME" > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker.service

EXPECTED_SERIAL="${DATA_VOLUME_ID//-/}"
DEVICE=''
for attempt in $(seq 1 120); do
  for candidate in /dev/nvme*n1; do
    [[ -b "$candidate" ]] || continue
    serial="$(lsblk -dn -o SERIAL "$candidate" | tr -d '-')"
    if [[ "$serial" == "$EXPECTED_SERIAL" ]]; then
      DEVICE="$candidate"
      break
    fi
  done
  [[ -n "$DEVICE" ]] && break
  sleep 5
done
[[ -n "$DEVICE" && -b "$DEVICE" ]] || { echo "Configured EBS volume did not appear: $DATA_VOLUME_ID" >&2; exit 1; }

FILESYSTEM_TYPE="$(blkid -s TYPE -o value "$DEVICE" 2>/dev/null || true)"
if [[ "$FILESYSTEM_TYPE" != ext4 ]]; then
  if [[ -z "$FILESYSTEM_TYPE" && -z "$(wipefs --no-act "$DEVICE" 2>/dev/null || true)" ]]; then
    echo 'Configured EBS volume appears blank. Recovery will not format it; stop and obtain explicit authorization before initializing it.' >&2
  else
    echo "Configured EBS volume has an unsupported or unrecognized filesystem ($FILESYSTEM_TYPE); recovery will not alter it." >&2
  fi
  exit 1
fi

DATA_UUID="$(blkid -s UUID -o value "$DEVICE")"
install -d -m 0750 /mnt/glassbox
FSTAB_ENTRY="$(awk '$2 == "/mnt/glassbox" { print $1 " " $3 }' /etc/fstab)"
if [[ -n "$FSTAB_ENTRY" ]]; then
  [[ "$FSTAB_ENTRY" == "UUID=$DATA_UUID ext4" ]] || { echo 'Unexpected /mnt/glassbox fstab entry; recovery will not replace it.' >&2; exit 1; }
else
  printf 'UUID=%s /mnt/glassbox ext4 defaults,nofail 0 2\n' "$DATA_UUID" >> /etc/fstab
fi
if mountpoint -q /mnt/glassbox; then
  MOUNTED_UUID="$(findmnt -n -o UUID --target /mnt/glassbox)"
  [[ "$MOUNTED_UUID" == "$DATA_UUID" ]] || { echo '/mnt/glassbox is mounted from a different volume; refusing recovery.' >&2; exit 1; }
else
  mount /mnt/glassbox
fi
MOUNTED_UUID="$(findmnt -n -o UUID --target /mnt/glassbox)"
[[ "$MOUNTED_UUID" == "$DATA_UUID" ]] || { echo 'Persistent EBS mount verification failed.' >&2; exit 1; }
install -d -o 999 -g 999 -m 0750 /mnt/glassbox/postgres-data
install -d -o 10001 -g 10001 -m 0750 /mnt/glassbox/glassbox-home

python3 - "$USER_DATA_FILE" <<'PY'
from pathlib import Path
import sys

user_data = Path(sys.argv[1]).read_text(encoding="utf-8")

def extract_block(destination: str, delimiter: str) -> str:
    marker = f"cat > {destination} <<'{delimiter}'\n"
    if user_data.count(marker) != 1:
        raise SystemExit(f"Expected exactly one cached bootstrap block for {destination}.")
    start = user_data.index(marker) + len(marker)
    end_marker = f"\n{delimiter}\n"
    end = user_data.find(end_marker, start)
    if end < 0:
        raise SystemExit(f"Cached bootstrap block for {destination} is incomplete.")
    return user_data[start:end] + "\n"

compose_helper = extract_block("/usr/local/sbin/glassbox-compose", "SCRIPT")
service_unit = extract_block("/etc/systemd/system/glassbox-demo.service", "UNIT")
if "--profile web" not in compose_helper or "POSTGRES_PASSWORD=" not in compose_helper:
    raise SystemExit("Cached Compose helper does not match the expected Glassbox deployment.")
if "Requires=mnt-glassbox.mount" not in service_unit or "ExecStart=/usr/local/sbin/glassbox-compose" not in service_unit:
    raise SystemExit("Cached systemd unit does not match the expected Glassbox deployment.")
Path("/usr/local/sbin/glassbox-compose").write_text(compose_helper, encoding="utf-8")
Path("/etc/systemd/system/glassbox-demo.service").write_text(service_unit, encoding="utf-8")
PY
chmod 0750 /usr/local/sbin/glassbox-compose
systemctl daemon-reload
systemctl enable --now glassbox-demo.service

web_ready=''
for attempt in $(seq 1 48); do
  if curl --fail --silent http://127.0.0.1:4173/healthz >/dev/null; then
    web_ready=yes
    break
  fi
  sleep 5
done
[[ "$web_ready" == yes ]] || { echo 'Glassbox frontend did not become healthy on 127.0.0.1:4173.' >&2; exit 1; }
curl --fail --silent http://127.0.0.1:8000/api/v1/ready >/dev/null
systemctl is-active --quiet glassbox-demo.service
echo 'Glassbox bootstrap recovery completed; frontend and API health checks passed.'
