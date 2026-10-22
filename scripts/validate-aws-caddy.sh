#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
terraform_dir="$repo_root/infra/terraform/aws"
caddy_image='caddy:2.11.7-alpine@sha256:24ec7b05bc532c7bb57f727030c5056e257ff7138b4b50460306819ff79362bd'

mkdir -p "$terraform_dir/.build"
validation_dir="$(mktemp -d "$terraform_dir/.build/caddy-validation.XXXXXX")"
trap 'rm -rf -- "$validation_dir"' EXIT

test_hash="$(docker run --rm --entrypoint caddy "$caddy_image" \
  hash-password --algorithm bcrypt --plaintext glassbox-validation-only)"
[[ "$test_hash" =~ ^\$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$ ]] || {
  echo 'Pinned Caddy image did not emit the expected bcrypt hash format.' >&2
  exit 1
}
printf 'validation-user %s\n' "$test_hash" > "$validation_dir/users.caddy"
chmod 0600 "$validation_dir/users.caddy"

for config in Caddyfile Caddyfile.local; do
  docker run --rm --entrypoint caddy \
    --env GLASSBOX_CADDY_SITE_ADDRESS=glassbox.example.invalid \
    --volume "$terraform_dir/$config:/etc/caddy/Caddyfile:ro" \
    --volume "$terraform_dir/glassbox-site.caddy:/etc/caddy/glassbox-site.caddy:ro" \
    --volume "$validation_dir/users.caddy:/etc/caddy/caddy-users.caddy:ro" \
    "$caddy_image" validate --config /etc/caddy/Caddyfile --adapter caddyfile
done

echo 'Caddy public-domain and loopback SSM configurations validated.'
