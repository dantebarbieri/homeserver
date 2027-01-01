#!/bin/sh
# Create-only NPM route. The app authenticates all trip data itself.
set -eu
domain=picks.danteb.com
case "${1:-}" in --check|--apply) ;; *) echo 'Use --check or --apply' >&2; exit 1 ;; esac
if [ "${PICKS_INNER:-}" != 1 ]; then
  if [ "$1" = --apply ]; then
    docker exec nginxproxymanager curl -fsS --max-time 5 -o /dev/null http://picks:8080/healthz
    code=$(docker exec nginxproxymanager curl -sS --max-time 5 -o /dev/null -w '%{http_code}' http://picks:8080/api/trip)
    [ "$code" = 401 ] || { echo 'Expected sign-in gate; check picks first' >&2; exit 1; }
  fi
  docker exec -i -e PICKS_INNER=1 bmc-ip-monitor sh -s -- "$1" < "$0"
  if [ "$1" = --apply ]; then docker exec nginxproxymanager nginx -t; fi
  exit 0
fi

: "${NPM_HOST:?}" "${NPM_PORT:?}" "${NPM_EMAIL:?}" "${NPM_PASSWORD:?}"
api="http://${NPM_HOST}:${NPM_PORT}/api"
token=$(jq -cn '{identity:env.NPM_EMAIL,secret:env.NPM_PASSWORD}' |
  curl -fsS --max-time 15 "$api/tokens" -H 'Content-Type: application/json' --data-binary @- |
  jq -er '.token | strings | select(length > 0)')
request() {
  printf 'Authorization: Bearer %s\n' "$token" |
    curl -fsS --max-time 30 -H @- -H 'Content-Type: application/json' "$api/nginx/$1" \
      ${2:+--data-binary} ${2:+"$2"}
}
matches() { jq -c --arg d "$domain" '[.[] | select(.domain_names | index($d))]'; }
for kind in redirection-hosts dead-hosts; do
  rows=$(request "$kind")
  [ "$(printf %s "$rows" | matches)" = '[]' ] || { echo "$domain is already taken" >&2; exit 1; }
done
hosts=$(request proxy-hosts)
cert=$(printf %s "$hosts" | jq -er '[.[]|select(.domain_names|index("dashdot.danteb.com"))][0].certificate_id|numbers|select(. > 0)')
request "certificates/$cert" | jq -e '.domain_names | index("*.danteb.com") != null' >/dev/null
settings=$(jq -cn --arg d "$domain" --argjson cert "$cert" '{
  domain_names:[$d],forward_scheme:"http",forward_host:"picks",forward_port:8080,
  certificate_id:$cert,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,http2_support:true,
  block_exploits:true,caching_enabled:false,allow_websocket_upgrade:false,access_list_id:0,
  advanced_config:"",locations:[]}')
found=$(printf %s "$hosts" | matches)
if [ "$found" = '[]' ]; then
  echo "$domain proxy: absent"
  [ "$1" = --apply ] || exit 0
  payload=$(printf %s "$settings" | jq -c '. + {meta:{letsencrypt_agree:false,dns_challenge:false}}')
  request proxy-hosts "$payload" | jq -e '.id|numbers|select(. > 0)' >/dev/null
  found=$(request proxy-hosts | matches)
fi
printf %s "$found" | jq -e --argjson want "$settings" '
  length == 1 and (.[0] | . as $row | (.enabled == true or .enabled == 1) and
  (.meta.nginx_online == true or .meta.nginx_online == 1) and
  all($want|keys[]; $row[.] == $want[.]))' >/dev/null || {
  echo "Unexpected $domain settings. Refusing to overwrite." >&2; exit 1;
}
echo "$domain proxy: configured"
