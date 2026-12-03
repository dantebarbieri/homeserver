#!/bin/sh
# Create the wake.danteb.com NPM proxy host for the native wake-web service
# (nixos/modules/wake-web.nix). Run on calcifer from docker/ after adding the
# Authelia rule in docker/docs/WAKE-WEB.md. Idempotent; refuses to overwrite
# a host it did not create.
set -eu

domain=wake.danteb.com
# br-wake-web's gateway (docker/compose.core.yml); the only path NPM has.
upstream=10.253.240.49
port=8787

if [ "${WAKE_PROXY_INNER:-}" != 1 ]; then
  policy() {
    docker exec authelia authelia access-control check-policy --config /config/configuration.yml \
      --url "https://$domain" --username policy-probe --groups "$1"
  }
  policy admins | grep -q "The policy 'two_factor'" ||
    { echo "$domain must have an admins-only two-factor rule first." >&2; exit 1; }
  policy users | grep -q "The policy 'deny'" ||
    { echo "$domain must deny non-admin users." >&2; exit 1; }
  # wake-web trusts Remote-User, so the snippet must overwrite whatever the
  # client sent with Authelia's answer.
  docker exec nginxproxymanager grep -qiE \
    '^[[:space:]]*proxy_set_header[[:space:]]+Remote-User[[:space:]]+\$' \
    /snippets/authelia-authrequest.conf ||
    { echo "authelia-authrequest.conf must set Remote-User from Authelia." >&2; exit 1; }
  # Any HTTP answer proves the route; wake-web may 401 a request without Remote-User.
  code=$(docker exec nginxproxymanager curl -s -o /dev/null -w '%{http_code}' "http://$upstream:$port/api/health" || true)
  [ "${code:-000}" != 000 ] ||
    { echo "NPM cannot reach wake-web at $upstream:$port (service down or br-wake-web missing)." >&2; exit 1; }
  docker exec -i -e WAKE_PROXY_INNER=1 bmc-ip-monitor sh -s < "$0"
  docker exec nginxproxymanager nginx -t
  exit 0
fi
: "${NPM_HOST:?}" "${NPM_PORT:?}" "${NPM_EMAIL:?}" "${NPM_PASSWORD:?}"
api="http://${NPM_HOST}:${NPM_PORT}/api"
login=$(jq -cn '{identity:env.NPM_EMAIL,secret:env.NPM_PASSWORD}')
token=$(curl -fsS -X POST "$api/tokens" -H 'Content-Type: application/json' --data-binary "$login" | jq -er .token)
request() {
  curl -fsS -X "$1" "$api$2" -H "Authorization: Bearer $token" \
    -H 'Content-Type: application/json' ${3:+--data-binary} ${3:+"$3"}
}
hosts=$(request GET /nginx/proxy-hosts)
config='include /snippets/authelia-location.conf;
location / {
    include /snippets/proxy.conf;
    include /snippets/authelia-authrequest.conf;
    proxy_pass $forward_scheme://$server:$port;
}'
existing=$(printf '%s' "$hosts" | jq -ce --arg domain "$domain" \
  '[.[]|select(any(.domain_names[]; . == $domain))] | if length <= 1 then . else error("Duplicate wake proxy hosts") end')
if [ "$(printf '%s' "$existing" | jq length)" = 1 ]; then
  if printf '%s' "$existing" | jq -e --arg domain "$domain" --arg host "$upstream" --argjson port "$port" --arg config "$config" \
    '.[0] | .domain_names == [$domain] and .forward_host == $host and .forward_port == $port and .advanced_config == $config and .enabled and .ssl_forced' >/dev/null; then
    echo "$domain proxy is configured."
    exit 0
  fi
  echo "Existing $domain proxy has unexpected settings; refusing to overwrite." >&2
  exit 1
fi
certificate=$(printf '%s' "$hosts" | jq -er '[.[]|select(.domain_names|index("dashdot.danteb.com"))][0].certificate_id | select(. > 0)')
payload=$(jq -cn --arg domain "$domain" --arg host "$upstream" --argjson port "$port" \
  --argjson certificate "$certificate" --arg config "$config" '{
  domain_names:[$domain],forward_scheme:"http",forward_host:$host,forward_port:$port,
  certificate_id:$certificate,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,http2_support:true,
  block_exploits:true,caching_enabled:false,allow_websocket_upgrade:false,access_list_id:0,locations:[],
  advanced_config:$config,meta:{letsencrypt_agree:false,dns_challenge:false}
}')
response=$(request POST /nginx/proxy-hosts "$payload")
printf '%s' "$response" | jq -e '(.enabled == true or .enabled == 1) and .meta.nginx_online != false and .meta.nginx_online != 0' >/dev/null || {
  echo "NPM did not confirm the new route. Inspect its sanitized status:" >&2
  printf '%s' "$response" | jq '{id,enabled,nginx_online:.meta.nginx_online,nginx_err:.meta.nginx_err}' >&2
  exit 1
}
echo "$domain proxy configured behind Authelia (admins, two-factor)."
