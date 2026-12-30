#!/bin/sh
# Create-only NPM routes for the public friend-room games. Run on Calcifer.
set -eu

die() { echo "$*" >&2; exit 1; }
[ "$#" = 3 ] || die "Usage: $0 pandemic|stratego|fivecrowns|flip7|rage FRONTEND_PORT --check|--apply"
game=$1 port=$2 mode=$3
alias=
case "$game" in
  pandemic|flip7|rage) ;;
  stratego) alias=field-tactics.danteb.com ;;
  fivecrowns) alias=five-crowns.danteb.com ;;
  *) die "Unknown game: $game" ;;
esac
case "$port" in ''|0*|*[!0-9]*) die "Expected a numeric frontend port" ;; esac
[ "$port" -le 65535 ] || die "Invalid frontend port"
case "$mode" in --check|--apply) ;; *) die "Choose --check or --apply" ;; esac
domain=$game.danteb.com

if [ "${GAME_PROXY_INNER:-}" != 1 ]; then
  if [ "$mode" = --apply ]; then
    docker exec nginxproxymanager curl --max-time 5 -fsS -o /dev/null "http://$game:$port/" ||
      die "NPM cannot reach the $game frontend"
  fi
  docker exec -i -e GAME_PROXY_INNER=1 bmc-ip-monitor sh -s -- "$@" < "$0"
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
redirects=$(request nginx/redirection-hosts)
dead=$(request nginx/dead-hosts)
certificate=$(printf '%s' "$hosts" | jq -er '
  [.[] | select(.domain_names | index("sorry.danteb.com"))] | select(length == 1) |
  .[0].certificate_id | select(. > 0)') || die "Cannot identify the Sorry TLS certificate"
cert=$(request "nginx/certificates/$certificate")
printf '%s' "$cert" | jq -e '.domain_names | index("*.danteb.com") != null' >/dev/null ||
  die "Certificate $certificate is not the *.danteb.com wildcard"
unset cert

common=$(jq -cn --argjson cert "$certificate" '{
  certificate_id:$cert,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,
  http2_support:true,block_exploits:true,advanced_config:""
}')
# Pandemic and Stratego put a seat token in the WebSocket URL; never log it in NPM.
api_config='location ^~ /api/ {
    access_log off;
    error_log /dev/null;
    if ($scheme = http) { return 403; }
    proxy_cache off;
    proxy_buffering off;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $http_connection;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $realip_remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 86400s;
    proxy_send_timeout 86400s;
    proxy_hide_header Cache-Control;
    add_header Cache-Control "no-store" always;
    proxy_pass $forward_scheme://$server:$port$request_uri;
}'
proxy=$(printf '%s' "$common" | jq -c --arg d "$domain" --arg g "$game" --argjson p "$port" --arg cfg "$api_config" \
  '. + {domain_names:[$d],forward_scheme:"http",forward_host:$g,forward_port:$p,advanced_config:$cfg,
        caching_enabled:false,allow_websocket_upgrade:true,access_list_id:0,locations:[]}')
redirect=$(printf '%s' "$common" | jq -c --arg a "$alias" --arg d "$domain" \
  '. + {domain_names:[$a],forward_scheme:"https",forward_domain_name:$d,forward_http_code:301,preserve_path:true}')

matches() {
  printf '%s' "$1" | jq -c --arg d "$2" '[.[] | select(.domain_names | index($d))]'
}
check_settings() {
  printf '%s' "$1" | jq -e --argjson want "$2" '
    . as $row | (.enabled == true or .enabled == 1) and
    (.meta.nginx_online == true or .meta.nginx_online == 1) and
    all($want | keys[]; $row[.] == $want[.])' >/dev/null
}
check_route() {
  name=$1 rows=$2 other=$3 want=$4
  [ "$(matches "$other" "$name")" = '[]' ] && [ "$(matches "$dead" "$name")" = '[]' ] ||
    die "Refusing to change an existing route of another type for $name"
  found=$(matches "$rows" "$name")
  if [ "$found" = '[]' ]; then echo absent; return; fi
  printf '%s' "$found" | jq -e 'length == 1' >/dev/null &&
    check_settings "$(printf '%s' "$found" | jq '.[0]')" "$want" ||
    die "Existing route for $name differs; no overwrite"
  echo configured
}
create_route() {
  payload=$(printf '%s' "$3" | jq -c '. + {meta:{letsencrypt_agree:false,dns_challenge:false}}')
  result=$(request "nginx/$1" "$payload")
  id=$(printf '%s' "$result" | jq -er '.id | numbers | select(. > 0)') || die "No NPM ID returned for $2"
  # The create response need not contain the reloaded nginx status; read it back.
  rows=$(request "nginx/$1")
  row=$(printf '%s' "$rows" | jq -ce --argjson id "$id" '[.[] | select(.id == $id)] | select(length == 1) | .[0]') ||
    die "Cannot find created route $2 (ID $id)"
  check_settings "$row" "$3" || die "NPM did not confirm $2 (ID $id); inspect before retrying"
  printf 'Created %s (NPM ID %s)\n' "$2" "$id"
}

# Detect conflicts on BOTH names before writing either one. Never PUT or DELETE.
proxy_state=$(check_route "$domain" "$hosts" "$redirects" "$proxy")
echo "$domain proxy: $proxy_state"
if [ -n "$alias" ]; then
  alias_state=$(check_route "$alias" "$redirects" "$hosts" "$redirect")
  echo "$alias redirect: $alias_state"
fi
if [ "$mode" = --apply ]; then
  if [ "$proxy_state" = absent ]; then create_route proxy-hosts "$domain" "$proxy"; fi
  if [ -n "$alias" ] && [ "$alias_state" = absent ]; then
    create_route redirection-hosts "$alias" "$redirect"
  fi
fi
