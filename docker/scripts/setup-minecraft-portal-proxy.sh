#!/bin/sh
# Create the NPM proxy host for minecraft-portal: the index at
# minecraft.danteb.com and the Earth, Matcha and Cities pages at earth, matcha
# and cities.danteb.com. The portal picks the page from the Host header. Public,
# no Authelia. Old names (mc.danteb.com) get 301 redirection hosts to the new
# ones. Run on calcifer from docker/. Idempotent; updates the domains of the
# portal's own proxy host and refuses to touch any host it did not create.
set -eu

domains='["minecraft.danteb.com","earth.danteb.com","matcha.danteb.com","cities.danteb.com"]'
redirects='{"mc.danteb.com":"earth.danteb.com"}'
upstream=minecraft-portal
port=8080

if [ "${PORTAL_PROXY_INNER:-}" != 1 ]; then
  docker exec nginxproxymanager curl -fsS -o /dev/null "http://$upstream:$port/healthz" ||
    { echo "NPM cannot reach $upstream:$port; start it with docker compose up -d $upstream." >&2; exit 1; }
  docker exec -i -e PORTAL_PROXY_INNER=1 -e PORTAL_DOMAINS="$domains" -e PORTAL_REDIRECTS="$redirects" \
    bmc-ip-monitor sh -s < "$0"
  docker exec nginxproxymanager nginx -t
  exit 0
fi
: "${NPM_HOST:?}" "${NPM_PORT:?}" "${NPM_EMAIL:?}" "${NPM_PASSWORD:?}" "${PORTAL_DOMAINS:?}" "${PORTAL_REDIRECTS:?}"
api="http://${NPM_HOST}:${NPM_PORT}/api"
login=$(jq -cn '{identity:env.NPM_EMAIL,secret:env.NPM_PASSWORD}')
token=$(curl -fsS -X POST "$api/tokens" -H 'Content-Type: application/json' --data-binary "$login" | jq -er .token)
request() {
  curl -fsS -X "$1" "$api$2" -H "Authorization: Bearer $token" \
    -H 'Content-Type: application/json' ${3:+--data-binary} ${3:+"$3"}
}
taken() {
  printf '%s' "$1" | jq -c --argjson domains "$2" \
    '[.[] | select(any(.domain_names[]; . as $d | $domains | index($d)))]'
}
confirm() {
  printf '%s' "$1" | jq -e '(.enabled == true or .enabled == 1) and .meta.nginx_online != false and .meta.nginx_online != 0' >/dev/null || {
    echo "NPM did not confirm the $2. Inspect its sanitized status:" >&2
    printf '%s' "$1" | jq '{id,enabled,nginx_online:.meta.nginx_online,nginx_err:.meta.nginx_err}' >&2
    exit 1
  }
}
sources=$(printf '%s' "$PORTAL_REDIRECTS" | jq -c 'keys')
for kind in redirection-hosts dead-hosts; do
  [ "$(taken "$(request GET "/nginx/$kind")" "$PORTAL_DOMAINS" | jq length)" = 0 ] ||
    { echo "A portal domain is already an NPM ${kind%s}; remove it first." >&2; exit 1; }
done
[ "$(taken "$(request GET /nginx/dead-hosts)" "$sources" | jq length)" = 0 ] ||
  { echo "An old portal domain is an NPM dead host; remove it first." >&2; exit 1; }
hosts=$(request GET /nginx/proxy-hosts)
# Reuse the wildcard certificate the other danteb.com hosts use.
certificate=$(printf '%s' "$hosts" | jq -er '[.[]|select(.domain_names|index("dashdot.danteb.com"))][0].certificate_id | select(. > 0)')
request GET "/nginx/certificates/$certificate" | jq -e '.domain_names | index("*.danteb.com")' >/dev/null ||
  { echo "Certificate $certificate is not the *.danteb.com wildcard." >&2; exit 1; }
existing=$(taken "$hosts" "$(jq -cn --argjson a "$PORTAL_DOMAINS" --argjson b "$sources" '$a + $b')")
case "$(printf '%s' "$existing" | jq length)" in
  0)
    payload=$(jq -cn --argjson domains "$PORTAL_DOMAINS" --arg host "$upstream" --argjson port "$port" \
      --argjson certificate "$certificate" '{
      domain_names:$domains,forward_scheme:"http",forward_host:$host,forward_port:$port,
      certificate_id:$certificate,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,http2_support:true,
      block_exploits:true,caching_enabled:false,allow_websocket_upgrade:false,access_list_id:0,locations:[],
      advanced_config:"",meta:{letsencrypt_agree:false,dns_challenge:false}
    }')
    confirm "$(request POST /nginx/proxy-hosts "$payload")" "new route"
    echo "minecraft-portal proxy created (public, no Authelia)." ;;
  1)
    printf '%s' "$existing" | jq -e --arg host "$upstream" --argjson port "$port" \
      '.[0] | .forward_host == $host and .forward_port == $port and .enabled and .ssl_forced' >/dev/null ||
      { echo "An existing proxy host uses a portal domain with other settings; refusing to overwrite." >&2; exit 1; }
    if printf '%s' "$existing" | jq -e --argjson domains "$PORTAL_DOMAINS" \
      '(.[0].domain_names | sort) == ($domains | sort)' >/dev/null; then
      echo "minecraft-portal proxy is configured."
    else
      id=$(printf '%s' "$existing" | jq -er '.[0].id')
      confirm "$(request PUT "/nginx/proxy-hosts/$id" "$(jq -cn --argjson d "$PORTAL_DOMAINS" '{domain_names:$d}')")" "renamed route"
      echo "minecraft-portal proxy host $id now serves $(printf '%s' "$PORTAL_DOMAINS" | jq -r 'join(", ")')."
    fi ;;
  *) echo "Several proxy hosts use portal domains; refusing to change them." >&2; exit 1 ;;
esac
redirections=$(request GET /nginx/redirection-hosts)
for source in $(printf '%s' "$sources" | jq -r '.[]'); do
  target=$(printf '%s' "$PORTAL_REDIRECTS" | jq -er --arg s "$source" '.[$s]')
  found=$(taken "$redirections" "$(jq -cn --arg s "$source" '[$s]')")
  case "$(printf '%s' "$found" | jq length)" in
    0)
      payload=$(jq -cn --arg source "$source" --arg target "$target" --argjson certificate "$certificate" '{
        domain_names:[$source],forward_scheme:"https",forward_domain_name:$target,forward_http_code:301,
        preserve_path:true,certificate_id:$certificate,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,
        http2_support:true,block_exploits:true,advanced_config:"",meta:{letsencrypt_agree:false,dns_challenge:false}
      }')
      confirm "$(request POST /nginx/redirection-hosts "$payload")" "redirect $source"
      echo "$source now redirects to $target." ;;
    1)
      printf '%s' "$found" | jq -e --arg s "$source" --arg t "$target" \
        '.[0] | .domain_names == [$s] and .forward_domain_name == $t and .enabled' >/dev/null ||
        { echo "$source is already a redirection host with other settings; refusing to overwrite." >&2; exit 1; }
      echo "$source redirect is configured." ;;
    *) echo "Several redirection hosts use $source; refusing to change them." >&2; exit 1 ;;
  esac
done