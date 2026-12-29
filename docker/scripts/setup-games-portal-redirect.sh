#!/bin/sh
# Create-only NPM redirect: games.danteb.com -> accounts.danteb.com, the games
# portal (docker/docs/ACCOUNTS.md). Run on Calcifer:
#   scripts/setup-games-portal-redirect.sh --check|--apply
set -eu

die() { echo "$*" >&2; exit 1; }
[ "$#" = 1 ] || die "Usage: $0 --check|--apply"
mode=$1
case "$mode" in --check|--apply) ;; *) die "Choose --check or --apply" ;; esac
domain=games.danteb.com
target=accounts.danteb.com

if [ "${PORTAL_REDIRECT_INNER:-}" != 1 ]; then
  docker exec -i -e PORTAL_REDIRECT_INNER=1 bmc-ip-monitor sh -s -- "$@" < "$0"
  if [ "$mode" = --apply ]; then docker exec nginxproxymanager nginx -t; fi
  exit 0
fi

# Use the existing monitor's login in place, never a host .env or a printed token.
: "${NPM_HOST:?}" "${NPM_PORT:?}" "${NPM_EMAIL:?}" "${NPM_PASSWORD:?}"
api="http://$NPM_HOST:$NPM_PORT/api"
token=$(jq -cn '{identity:env.NPM_EMAIL,secret:env.NPM_PASSWORD}' |
  curl --max-time 15 -fsS "$api/tokens" -H 'Content-Type: application/json' --data-binary @- |
  jq -er '.token | strings | select(length > 0)') || die "NPM login failed"
request() {
  printf 'Authorization: Bearer %s\n' "$token" |
    curl --max-time 30 -fsS -H @- -H 'Content-Type: application/json' "$api/$1" \
      ${2:+--data-binary} ${2:+"$2"}
}
matches() { printf '%s' "$1" | jq -c --arg d "$domain" '[.[] | select(.domain_names | index($d))]'; }
check_settings() {
  printf '%s' "$1" | jq -e --argjson want "$want" '
    length == 1 and (.[0] as $row | ($row.enabled == true or $row.enabled == 1) and
    ($row.meta.nginx_online == true or $row.meta.nginx_online == 1) and
    all($want | keys[]; $row[.] == $want[.]))' >/dev/null
}

hosts=$(request nginx/proxy-hosts)
dead=$(request nginx/dead-hosts)
[ "$(matches "$hosts")" = '[]' ] && [ "$(matches "$dead")" = '[]' ] ||
  die "Refusing: $domain already has a proxy or dead host"
# Share the target's certificate; it must be the wildcard to cover this name.
certificate=$(printf '%s' "$hosts" | jq -er --arg t "$target" '
  [.[] | select(.domain_names | index($t))] | select(length == 1) |
  .[0].certificate_id | select(. > 0)') || die "Cannot identify the $target certificate"
request "nginx/certificates/$certificate" |
  jq -e '.domain_names | index("*.danteb.com") != null' >/dev/null ||
  die "Certificate $certificate is not the *.danteb.com wildcard"
want=$(jq -cn --argjson cert "$certificate" --arg d "$domain" --arg t "$target" '{
  domain_names:[$d],forward_scheme:"https",forward_domain_name:$t,forward_http_code:301,
  preserve_path:true,certificate_id:$cert,ssl_forced:true,hsts_enabled:true,
  hsts_subdomains:false,http2_support:true,block_exploits:true,advanced_config:""}')

found=$(matches "$(request nginx/redirection-hosts)")
if [ "$found" != '[]' ]; then
  check_settings "$found" || die "Existing redirect for $domain differs; no overwrite"
  echo "$domain redirect: configured"
  exit 0
fi
echo "$domain redirect: absent"
[ "$mode" = --apply ] || exit 0

payload=$(printf '%s' "$want" | jq -c '. + {meta:{letsencrypt_agree:false,dns_challenge:false}}')
request nginx/redirection-hosts "$payload" >/dev/null
check_settings "$(matches "$(request nginx/redirection-hosts)")" ||
  die "NPM did not confirm $domain; inspect before retrying"
echo "Created $domain -> $target"
