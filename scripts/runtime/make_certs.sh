#!/usr/bin/env bash
# Create the self-signed HTTPS certificate for the LAN gateway: certs/lan.pem and certs/lan-key.pem.
# The address comes from LAN_HOST in .env. Existing files are kept unless you pass --force.
# The private key is never printed, and certs/ is git-ignored.
#
# Usage:
#   bash scripts/runtime/make_certs.sh            create the certificate if it is missing
#   bash scripts/runtime/make_certs.sh --force    replace the existing certificate (phones must trust it again)
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

force=0
[[ "${1:-}" == --force ]] && force=1

lan_host="$(grep -E '^LAN_HOST=' .env 2>/dev/null | cut -d= -f2- | tr -d '"' || true)"
if [[ -z "$lan_host" ]]; then
    echo "LAN_HOST is not set in .env (for example LAN_HOST=192.168.1.50)." >&2
    exit 1
fi
if ! [[ "$lan_host" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then
    echo "LAN_HOST must be an IPv4 address: $lan_host" >&2
    exit 1
fi

mkdir -p certs
if [[ -f certs/lan.pem && -f certs/lan-key.pem && $force -eq 0 ]]; then
    echo "certs/lan.pem and certs/lan-key.pem already exist; kept. Use --force to replace them."
    exit 0
fi

umask 077
config="$(mktemp)"
trap 'rm -f "$config"' EXIT
cat >"$config" <<CFG
[req]
distinguished_name = dn
x509_extensions = v3
prompt = no
[dn]
CN = $lan_host
[v3]
subjectAltName = IP:$lan_host, IP:127.0.0.1, DNS:localhost
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
CFG

openssl req -x509 -newkey rsa:2048 -sha256 -days 365 -nodes \
    -keyout certs/lan-key.pem -out certs/lan.pem -config "$config" 2>/dev/null
chmod 600 certs/lan-key.pem
chmod 644 certs/lan.pem
echo "Created certs/lan.pem (valid 365 days) for $lan_host, 127.0.0.1 and localhost."
echo "Trust certs/lan.pem on each phone or browser; the browser warning is expected until then."
