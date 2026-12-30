#!/usr/bin/env bash
# Generate the topic rules and throwaway TEST credentials for the local broker. Never use them elsewhere.
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE="eclipse-mosquitto:2.1.4-alpine@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4"
PREFIX="${IOT_TOPIC_PREFIX:-site1}"
if ! [[ "$PREFIX" =~ ^[a-z][a-z0-9_-]{0,30}$ ]]; then
  echo "IOT_TOPIC_PREFIX must match [a-z][a-z0-9_-]{0,30}" >&2
  exit 2
fi
mkdir -p secrets
# The folder ignores itself, so it stays out of git wherever the project moves it.
printf '*\n' >secrets/.gitignore

# The rules are rewritten on every run so a changed prefix takes effect. %u is the authenticated user name.
cat >secrets/acl <<ACL
user gateway
topic read ${PREFIX}/v1/devices/+/telemetry
topic write ${PREFIX}/v1/devices/+/ack

pattern write ${PREFIX}/v1/devices/%u/telemetry
pattern read ${PREFIX}/v1/devices/%u/ack
ACL
chmod 0644 secrets/acl

if [ -f secrets/passwd ] && [ -f secrets/dev.env ]; then
  echo "credentials already exist in $PWD/secrets (delete the folder to rotate)"
  exit 0
fi

# Build in a scratch folder: nothing is published unless hashing succeeds.
umask 077
work=$(mktemp -d secrets/.new.XXXXXX)
trap 'rm -f "$work/passwd" "$work/dev.env"; rmdir "$work" 2>/dev/null || true' EXIT
random() { LC_ALL=C tr -dc 'a-zA-Z0-9' </dev/urandom | head -c 32 || true; }
gateway_pw=$(random)
device_pw=$(random)
if [ "${#gateway_pw}" -ne 32 ] || [ "${#device_pw}" -ne 32 ]; then
  echo "could not generate random passwords" >&2
  exit 1
fi
printf 'IOT_GATEWAY_PASSWORD=%s\nIOT_DEVICE_PASSWORD=%s\n' "$gateway_pw" "$device_pw" >"$work/dev.env"
printf 'gateway:%s\ndev-001:%s\n' "$gateway_pw" "$device_pw" >"$work/passwd"
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/$work:/work" "$IMAGE" mosquitto_passwd -U /work/passwd
# The broker runs as another user inside the container and must be able to read the hashed file.
chmod 0644 "$work/passwd"
mv "$work/passwd" secrets/passwd
mv "$work/dev.env" secrets/dev.env
echo "test credentials written to $PWD/secrets"
