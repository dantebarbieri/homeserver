#!/bin/sh
# Create the NPM proxy host for minecraft-portal: the index at
# minecraft.danteb.com and the Earth, Matcha and Cities pages at mc, matcha and
# cities.danteb.com. The portal picks the page from the Host header. Public, no
# Authelia. Run on calcifer from docker/. Idempotent; refuses to overwrite a
# host it did not create.
set -eu

domains='["minecraft.danteb.com","mc.danteb.com","matcha.danteb.com","cities.danteb.com"]'
upstream=minecraft-portal
port=8080

if [ "${PORTAL_PROXY_INNER:-}" != 1 ]; then
  docker exec nginxproxymanager curl -fsS -o /dev/null "http://$upstream:$port/healthz" ||
    { echo "NPM cannot reach $upstream:$port; start it with docker compose up -d $upstream." >&2; exit 1; }
  docker exec -i -e PORTAL_PROXY_INNER=1 -e PORTAL_DOMAINS="$domains" bmc-ip-monitor sh -s < "$0"
  docker exec nginxproxymanager nginx -t
  exit 0
fi
: "${NPM_HOST:?}" "${NPM_PORT:?}" "${NPM_EMAIL:?}" "${NPM_PASSWORD:?}" "${PORTAL_DOMAINS:?}"
api="http://${NPM_HOST}:${NPM_PORT}/api"
login=$(jq -cn '{identity:env.NPM_EMAIL,secret:env.NPM_PASSWORD}')
token=$(curl -fsS -X POST "$api/tokens" -H 'Content-Type: application/json' --data-binary "$login" | jq -er .token)
request() {
  curl -fsS -X "$1" "$api$2" -H "Authorization: Bearer $token" \
    -H 'Content-Type: application/json' ${3:+--data-binary} ${3:+"$3"}
}
taken() {
  printf '%s' "$1" | jq -c --argjson domains "$PORTAL_DOMAINS" \
    '[.[] | select(any(.domain_names[]; . as $d | $domains | index($d)))]'
}
for kind in redirection-hosts dead-hosts; do
  [ "$(taken "$(request GET "/nginx/$kind")" | jq length)" = 0 ] ||
    { echo "A portal domain is already an NPM ${kind%s}; remove it first." >&2; exit 1; }
done
hosts=$(request GET /nginx/proxy-hosts)
existing=$(taken "$hosts")
case "$(printf '%s' "$existing" | jq length)" in
  0) ;;
  1)
    if printf '%s' "$existing" | jq -e --argjson domains "$PORTAL_DOMAINS" --arg host "$upstream" --argjson port "$port" \
      '.[0] | (.domain_names | sort) == ($domains | sort) and .forward_host == $host and .forward_port == $port and .enabled and .ssl_forced' >/dev/null; then
      echo "minecraft-portal proxy is configured."
      exit 0
    fi
    echo "An existing proxy host uses a portal domain with other settings; refusing to overwrite." >&2
    exit 1 ;;
  *) echo "Several proxy hosts use portal domains; refusing to change them." >&2; exit 1 ;;
esac
# Reuse the wildcard certificate the other danteb.com hosts use.
certificate=$(printf '%s' "$hosts" | jq -er '[.[]|select(.domain_names|index("dashdot.danteb.com"))][0].certificate_id | select(. > 0)')
request GET "/nginx/certificates/$certificate" | jq -e '.domain_names | index("*.danteb.com")' >/dev/null ||
  { echo "Certificate $certificate is not the *.danteb.com wildcard." >&2; exit 1; }
payload=$(jq -cn --argjson domains "$PORTAL_DOMAINS" --arg host "$upstream" --argjson port "$port" \
  --argjson certificate "$certificate" '{
  domain_names:$domains,forward_scheme:"http",forward_host:$host,forward_port:$port,
  certificate_id:$certificate,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,http2_support:true,
  block_exploits:true,caching_enabled:false,allow_websocket_upgrade:false,access_list_id:0,locations:[],
  advanced_config:"",meta:{letsencrypt_agree:false,dns_challenge:false}
}')
response=$(request POST /nginx/proxy-hosts "$payload")
printf '%s' "$response" | jq -e '(.enabled == true or .enabled == 1) and .meta.nginx_online != false and .meta.nginx_online != 0' >/dev/null || {
  echo "NPM did not confirm the new route. Inspect its sanitized status:" >&2
  printf '%s' "$response" | jq '{id,enabled,nginx_online:.meta.nginx_online,nginx_err:.meta.nginx_err}' >&2
  exit 1
}
echo "minecraft-portal proxy configured (public, no Authelia)."
