#!/bin/sh
# Creates the NPM proxy host for vacation.danteb.com after checking Authelia:
# one_factor for admins and the vacation group, deny for everyone else, and the
# vacation group denied on every other Authelia-protected host. A host with the
# original sign-in-only route, or the one that only exposed the PwC icons, is
# upgraded to serve both plans' home-screen icons without sign-in. Run on the server.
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

# Only the home-screen icons skip sign-in: iOS fetches them without the session cookie.
# Passing $uri sends the normalized path, so /api/../icon.svg reaches the app as /icon.svg.
route() { # public icon path regex, or empty for none
  printf 'include /snippets/authelia-location.conf;\n'
  [ -z "$1" ] || printf 'location ~ %s {\n    limit_except GET { deny all; }\n    include /snippets/proxy.conf;\n    proxy_pass $forward_scheme://$server:$port$uri;\n}\n' "$1"
  printf 'location / {\n    include /snippets/proxy.conf;\n    include /snippets/authelia-authrequest.conf;\n    proxy_pass $forward_scheme://$server:$port;\n}'
}
config=$(route '^/(microsoft/)?(apple-touch-icon\.png|icon\.svg|icon-(192|512)\.png)$')
# Earlier versions of this script made these; they are upgraded in place.
legacy_config=$(route '')
pwc_icons_config=$(route '^/(apple-touch-icon\.png|icon\.svg|icon-(192|512)\.png)$')
online='(.enabled == true or .enabled == 1) and .meta.nginx_online != false and .meta.nginx_online != 0'
existing=$(printf '%s' "$hosts" | jq -c --arg domain "$domain" '[.[]|select(.domain_names|index($domain))]')
if [ "$(printf '%s' "$existing" | jq length)" != 0 ]; then
  has() { # advanced config
    printf '%s' "$existing" | jq -e --arg config "$1" --arg domain "$domain" '
      length == 1 and (.[0] | .domain_names == [$domain] and .forward_host == "vacation-planner" and
      .forward_scheme == "http" and .forward_port == 8080 and .advanced_config == $config and
      (.ssl_forced == true or .ssl_forced == 1) and (.certificate_id > 0) and '"$online"')' >/dev/null
  }
  if has "$config"; then
    echo "Vacation proxy already configured."
    exit 0
  fi
  for old in "$legacy_config" "$pwc_icons_config"; do
    has "$old" || continue
    id=$(printf '%s' "$existing" | jq -er '.[0].id | select(type == "number" and . > 0)')
    put() { request PUT "/nginx/proxy-hosts/$id" "$(jq -cn --arg config "$1" '{advanced_config:$config}')" |
      jq -e "$online" >/dev/null; }
    if put "$config"; then
      echo "Vacation proxy updated: home-screen icons are public, everything else still needs sign-in."
      exit 0
    fi
    if put "$old"; then
      echo "NPM rejected the icon update; the previous config is restored." >&2
    else
      echo "NPM rejected the icon update and the previous config could not be restored; check https://$domain now." >&2
    fi
    exit 1
  done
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
request POST /nginx/proxy-hosts "$payload" | jq -e "$online" >/dev/null || {
  echo "NPM did not confirm the route; inspect its status before proceeding." >&2
  exit 1
}
echo "Vacation proxy created at https://$domain with Authelia one-factor sign-in."
