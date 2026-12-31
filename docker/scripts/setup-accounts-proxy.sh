#!/bin/sh
# Create-only NPM proxy host for accounts.danteb.com (docker/docs/ACCOUNTS.md).
# Run on Calcifer:  scripts/setup-accounts-proxy.sh --check|--apply
set -eu

die() { echo "$*" >&2; exit 1; }
[ "$#" = 1 ] || die "Usage: $0 --check|--apply"
mode=$1
case "$mode" in --check|--apply) ;; *) die "Choose --check or --apply" ;; esac
domain=accounts.danteb.com

if [ "${ACCOUNTS_PROXY_INNER:-}" != 1 ]; then
  if [ "$mode" = --apply ]; then
    docker exec nginxproxymanager curl --max-time 5 -fsS -o /dev/null http://accounts:8080/accounts/v1/ready ||
      die "NPM cannot reach accounts:8080 (is it on compose_accounts_proxy?)"
  fi
  docker exec -i -e ACCOUNTS_PROXY_INNER=1 bmc-ip-monitor sh -s -- "$@" < "$0"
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
hosts=$(request nginx/proxy-hosts)
others=$(printf '%s\n%s' "$(request nginx/redirection-hosts)" "$(request nginx/dead-hosts)" | jq -cs 'add')
certificate=$(printf '%s' "$hosts" | jq -er '
  [.[] | select(.domain_names | index("sorry.danteb.com"))] | select(length == 1) |
  .[0].certificate_id | select(. > 0)') || die "Cannot identify the *.danteb.com certificate"
request "nginx/certificates/$certificate" |
  jq -e '.domain_names | index("*.danteb.com") != null' >/dev/null ||
  die "Certificate $certificate is not the *.danteb.com wildcard"

# Server-level so NPM's own `location /` inherits it: the event stream (SSE)
# must not be buffered or cached. NPM appends the client to X-Forwarded-For,
# and accounts takes the rightmost hop that is not a trusted proxy.
config='proxy_buffering off;
proxy_cache off;
proxy_read_timeout 1h;
proxy_send_timeout 1h;'
# Block Common Exploits is off: this is an API (JSON bodies, OAuth callbacks).
want=$(jq -cn --argjson cert "$certificate" --arg d "$domain" --arg cfg "$config" '{
  domain_names:[$d],forward_scheme:"http",forward_host:"accounts",forward_port:8080,
  certificate_id:$cert,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,
  http2_support:true,block_exploits:false,caching_enabled:false,
  allow_websocket_upgrade:true,access_list_id:0,advanced_config:$cfg,locations:[]}')

matches() { printf '%s' "$1" | jq -c --arg d "$domain" '[.[] | select(.domain_names | index($d))]'; }
check_settings() {
  printf '%s' "$1" | jq -e --argjson want "$want" '
    . as $row | (.enabled == true or .enabled == 1) and
    (.meta.nginx_online == true or .meta.nginx_online == 1) and
    all($want | keys[]; $row[.] == $want[.])' >/dev/null
}

[ "$(matches "$others")" = '[]' ] || die "Refusing: $domain already has a redirection or dead host"
found=$(matches "$hosts")
if [ "$found" != '[]' ]; then
  if ! printf '%s' "$found" | jq -e 'length == 1' >/dev/null ||
    ! check_settings "$(printf '%s' "$found" | jq '.[0]')"; then
    die "Existing proxy host for $domain differs; no overwrite"
  fi
  echo "$domain proxy: configured"
  exit 0
fi
echo "$domain proxy: absent"
[ "$mode" = --apply ] || exit 0

payload=$(printf '%s' "$want" | jq -c '. + {meta:{letsencrypt_agree:false,dns_challenge:false}}')
id=$(request nginx/proxy-hosts "$payload" | jq -er '.id | numbers | select(. > 0)') ||
  die "No NPM ID returned for $domain"
row=$(request nginx/proxy-hosts | jq -ce --argjson id "$id" '[.[] | select(.id == $id)] | select(length == 1) | .[0]') ||
  die "Cannot find created route $domain (ID $id)"
check_settings "$row" || die "NPM did not confirm $domain (ID $id); inspect before retrying"
printf 'Created %s (NPM ID %s)\n' "$domain" "$id"
