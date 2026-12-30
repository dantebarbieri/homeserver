#!/usr/bin/env bash
# Generates the shared-accounts secrets under ${DATA}/accounts/secrets.
# Never overwrites an existing file; re-running only fills gaps and fixes
# ownership. Needs the docker group (it runs openssl/chown in a throwaway
# Alpine container as root), not sudo. docs/ACCOUNTS.md.
#
#   scripts/accounts-secrets.sh init        create missing secrets, fix perms
#   scripts/accounts-secrets.sh fix-perms   only fix ownership/modes
#   scripts/accounts-secrets.sh oauth discord|github|google
#                                           store an OAuth app's client ID and
#                                           secret (prompted, or two stdin lines)
set -euo pipefail

cd "$(dirname "$0")/.."
DATA=${DATA:-$(sed -n 's/^DATA=//p' .env 2>/dev/null | tail -n1)}
DATA=${DATA:-/srv/docker/data}
DIR="$DATA/accounts/secrets"

case "${1:-}" in
    init) mode=init ;;
    fix-perms) mode=fix ;;
    oauth)
        mode=fix
        provider=${2:-}
        case "$provider" in discord|github|google) ;; *) echo "usage: $0 oauth discord|github|google" >&2; exit 64 ;; esac
        [ -d "$DIR" ] || { echo "run $0 init first" >&2; exit 1; }
        if [ -t 0 ]; then
            read -rp "$provider client ID: " id
            read -rsp "$provider client secret: " secret
            echo
        else
            IFS= read -r id
            IFS= read -r secret
        fi
        [ -n "$id" ] && [ -n "$secret" ] || { echo "both values are required" >&2; exit 1; }
        printf '%s\n%s\n' "$id" "$secret" | docker run --rm -i -e P="$provider" -v "$DIR:/s" alpine:3 sh -eu -c '
            umask 077
            mkdir -p /s/oauth
            IFS= read -r id
            IFS= read -r secret
            printf %s "$id" >"/s/oauth/${P}_client_id"
            printf %s "$secret" >"/s/oauth/${P}_client_secret"'
        unset id secret
        echo "stored $provider credentials; restart accounts to enable it: docker restart accounts" ;;
    *) echo "usage: $0 init|fix-perms|oauth PROVIDER" >&2; exit 64 ;;
esac

# uid that reads each game's credential (the accounts service reads them all
# through its group, 10001). Stratego's distroless image runs as nonroot.
docker run --rm -i -e MODE="$mode" -v "$DIR:/s" alpine:3 sh -eu <<'EOF'
command -v openssl >/dev/null || apk add --no-cache -q openssl >/dev/null
umask 077
new() { [ ! -e "/s/$1" ]; }
if [ "$MODE" = init ]; then
    new signing_key.pem && openssl genpkey -algorithm Ed25519 -out /s/signing_key.pem && echo "created signing_key.pem"
    new rotate_key && openssl rand -hex 32 > /s/rotate_key && echo "created rotate_key"
    if new vapid_private.pem; then
        openssl ecparam -name prime256v1 -genkey -noout -out /s/vapid_private.pem
        rm -f /s/vapid_public
        echo "created vapid_private.pem"
    fi
    if new vapid_public; then
        openssl ec -in /s/vapid_private.pem -pubout -outform DER 2>/dev/null \
            | tail -c 65 | base64 | tr -d '\n=' | tr '/+' '_-' > /s/vapid_public
        echo "created vapid_public"
    fi
    for g in pandemic stratego sorry skyjo fivecrowns flip7 rage; do
        new "${g}_accounts_credential" && openssl rand -hex 32 > "/s/${g}_accounts_credential" \
            && echo "created ${g}_accounts_credential"
    done
    mkdir -p /s/oauth
fi
chown 10001:10001 /s
chmod 0750 /s
for f in signing_key.pem rotate_key vapid_private.pem; do
    [ -e "/s/$f" ] && chown 10001:10001 "/s/$f" && chmod 0400 "/s/$f"
done
[ -e /s/vapid_public ] && chown 10001:10001 /s/vapid_public && chmod 0444 /s/vapid_public
for pair in pandemic:65534 stratego:65532 sorry:0 skyjo:0 fivecrowns:65534 flip7:65534 rage:65534; do
    g=${pair%%:*} uid=${pair#*:}
    f="/s/${g}_accounts_credential"
    [ -e "$f" ] && chown "$uid:10001" "$f" && chmod 0440 "$f"
done
if [ -d /s/oauth ]; then
    chown 10001:10001 /s/oauth
    chmod 0750 /s/oauth
    find /s/oauth -type f -exec chown 10001:10001 {} + -exec chmod 0400 {} +
fi
echo "permissions ok"
EOF
