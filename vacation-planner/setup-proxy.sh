#!/bin/sh
# Creates the NPM proxy host for vacation.danteb.com after checking Authelia:
# one_factor for admins and the vacation group, deny for everyone else, and the
# vacation group denied on every other Authelia-protected host. Run on the server.
set -eu

domain=vacation.danteb.com
group=${VACATION_GROUP:-vacation}

if [ -z "${VACATION_PROXY_INNER:-}" ]; then
  policy() { # url, groups (comma-separated or empty), expected policy...
    url=$1 groups=$2
    shift 2
    if [ -n "$groups" ]; then
      out=$(docker exec authelia authelia access-control check-policy --config /config/configuration.yml \
        --url "$url" --username policy-probe --groups "$groups")
    else
      out=$(docker exec authelia authelia access-control check-policy --config /config/configuration.yml \
        --url "$url" --username policy-probe)
    fi
    for want in "$@"; do
      printf '%s' "$out" | grep -q "The policy '$want'" && return 0
    done
    return 1
  }
  policy "https://$domain" admins one_factor ||
    { echo "Admins need one_factor on $domain; add the rules in vacation-planner/README.md first." >&2; exit 1; }
  policy "https://$domain" "$group" one_factor ||
    { echo "Group '$group' needs one_factor on $domain." >&2; exit 1; }
  { policy "https://$domain" users deny && policy "https://$domain" "" deny; } ||
    { echo "Other users must be denied on $domain." >&2; exit 1; }

  # Accounts in the vacation group must not reach any other SSO-protected service.
  others=$(docker exec -i -e VACATION_PROXY_INNER=list bmc-ip-monitor sh -s < "$0")
  leaks="" checked=0
  for other in $others; do
    [ "$other" = "$domain" ] && continue
    checked=$((checked + 1))
    policy "https://$other" "$group" deny bypass || leaks="$leaks $other"
  done
  [ -z "$leaks" ] || {
    echo "Group '$group' is not denied on:$leaks" >&2
    echo "Keep 'group:$group' out of other rules. If a rule without a subject grants those hosts," >&2
    echo "add a rule before it: domain: [those hosts], subject: 'group:$group', policy: deny." >&2
    exit 1
  }
  echo "Authelia policy OK ($checked other protected hosts checked)."

  docker exec -i -e VACATION_PROXY_INNER=apply bmc-ip-monitor sh -s < "$0"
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

if [ "$VACATION_PROXY_INNER" = list ]; then
  printf '%s' "$hosts" | jq -r '.[] | select((.advanced_config // "") | test("authelia-authrequest")) | .domain_names[]' | sort -u
  exit 0
fi

config='include /snippets/authelia-location.conf;
location / {
    include /snippets/proxy.conf;
    include /snippets/authelia-authrequest.conf;
    proxy_pass $forward_scheme://$server:$port;
}'
existing=$(printf '%s' "$hosts" | jq -c --arg domain "$domain" '[.[]|select(.domain_names|index($domain))]')
if [ "$(printf '%s' "$existing" | jq length)" != 0 ]; then
  if printf '%s' "$existing" | jq -e --arg config "$config" --arg domain "$domain" '
    length == 1 and (.[0] | .domain_names == [$domain] and .forward_host == "vacation-planner" and
    .forward_scheme == "http" and .forward_port == 8080 and .advanced_config == $config and
    (.enabled == true or .enabled == 1) and (.ssl_forced == true or .ssl_forced == 1) and
    (.certificate_id > 0) and .meta.nginx_online != false and .meta.nginx_online != 0)' >/dev/null; then
    echo "Vacation proxy already configured."
    exit 0
  fi
  echo "Unexpected existing $domain proxy; refusing to overwrite." >&2
  exit 1
fi
certificate=$(request GET /nginx/certificates | jq -er --arg domain "$domain" '
  [.[]|select(any(.domain_names[]; . == "*.danteb.com" or . == $domain))]
  | sort_by(.expires_on) | last | .id | select(. > 0)') || {
  echo "NPM needs a certificate covering $domain." >&2
  exit 1
}
payload=$(jq -cn --argjson certificate "$certificate" --arg config "$config" --arg domain "$domain" '{
  domain_names:[$domain],forward_scheme:"http",forward_host:"vacation-planner",forward_port:8080,
  certificate_id:$certificate,ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,http2_support:true,
  block_exploits:true,caching_enabled:false,allow_websocket_upgrade:false,access_list_id:0,locations:[],
  advanced_config:$config,meta:{letsencrypt_agree:false,dns_challenge:false}
}')
request POST /nginx/proxy-hosts "$payload" | jq -e '
  (.enabled == true or .enabled == 1) and .meta.nginx_online != false and .meta.nginx_online != 0' >/dev/null || {
  echo "NPM did not confirm the route; inspect its status before proceeding." >&2
  exit 1
}
echo "Vacation proxy created at https://$domain with Authelia one-factor sign-in."
