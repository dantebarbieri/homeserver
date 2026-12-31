#!/bin/sh
# Moves the games' NPM hosts to https://games.danteb.com and back
# (docker/docs/GAMES-ORIGIN-CUTOVER.md). Run on Calcifer:
#   scripts/setup-games-origin-proxy.sh --check|--apply|--rollback [STATE_FILE]
#
# Unlike the create-only scripts this one changes existing hosts, but only the
# eleven named below and only from the settings it expects. The first --apply
# saves those settings to STATE_FILE (default ~/games-origin/npm-before.json)
# before changing anything; later runs keep that file. --apply and --rollback
# can both be repeated after a failure.
set -eu

die() { echo "$*" >&2; exit 1; }
usage="Usage: $0 --check|--apply|--rollback [STATE_FILE]"
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || die "$usage"
mode=$1
state_file=${2:-$HOME/games-origin/npm-before.json}

if [ "${GAMES_ORIGIN_INNER:-}" != 1 ]; then
  case "$mode" in --check|--apply|--rollback) ;; *) die "$usage" ;; esac
  inner() {
    docker exec -i -e GAMES_ORIGIN_INNER=1 -e GAMES_ORIGIN_STATE bmc-ip-monitor sh -s -- "$1" < "$0"
  }
  GAMES_ORIGIN_STATE=
  export GAMES_ORIGIN_STATE
  if [ "$mode" = --apply ]; then
    npm_get() { docker exec nginxproxymanager curl --max-time 5 -fsS -o /dev/null -H "Host: $1.danteb.com" "http://games-edge:8080$2"; }
    npm_get games /accounts/v1/ready || die "Accounts does not answer through games-edge"
    for game in skyjo sorry pandemic stratego fivecrowns flip7 rage; do
      npm_get games "/$game/" || die "$game does not answer through games-edge"
      npm_get "$game" / || die "games-edge does not redirect $game.danteb.com"
    done
    if [ ! -e "$state_file" ]; then
      umask 077
      mkdir -p "$(dirname "$state_file")"
      inner snapshot > "$state_file.new" && [ -s "$state_file.new" ] ||
        { rm -f "$state_file.new"; die "Nothing was changed"; }
      mv "$state_file.new" "$state_file"
      echo "Saved the previous settings to $state_file"
    fi
  fi
  if [ -s "$state_file" ]; then
    GAMES_ORIGIN_STATE=$(cat "$state_file")
  elif [ "$mode" != --check ]; then
    die "No saved settings in $state_file"
  fi
  inner "$mode"
  if [ "$mode" != --check ]; then docker exec nginxproxymanager nginx -t; fi
  exit 0
fi

# Use the existing monitor's login in place, never a host .env or a printed token.
: "${NPM_HOST:?}" "${NPM_PORT:?}" "${NPM_EMAIL:?}" "${NPM_PASSWORD:?}"
api="http://$NPM_HOST:$NPM_PORT/api"
token=$(jq -cn '{identity:env.NPM_EMAIL,secret:env.NPM_PASSWORD}' |
  curl --max-time 15 -fsS "$api/tokens" -H 'Content-Type: application/json' --data-binary @- |
  jq -er '.token | strings | select(length > 0)') || die "NPM login failed"
request() { # request METHOD PATH [BODY]
  printf 'Authorization: Bearer %s\n' "$token" |
    curl --max-time 30 -fsS -X "$1" -H @- -H 'Content-Type: application/json' "$api/nginx/$2" \
      ${3:+--data-binary} ${3:+"$3"}
}

# Caddy writes the access log, without query strings: seat tokens and sign-in
# codes travel in them. $realip_remote_addr is the real peer; NPM would
# otherwise believe an X-Real-IP sent from the LAN.
edge_config='access_log off;
location / {
    error_log /dev/null;
    proxy_cache off;
    proxy_buffering off;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $http_connection;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $realip_remote_addr;
    proxy_set_header X-Real-IP $realip_remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 86400s;
    proxy_send_timeout 86400s;
    proxy_pass $forward_scheme://$server:$port$request_uri;
}'
# no-store: browsers keep a plain 301 for good, which would outlive a rollback.
alias_config='access_log off;
add_header Cache-Control "no-store" always;
location / {
    return 301 https://games.danteb.com/GAME$request_uri;
}'

# In --apply order: the new address first, Accounts last. --rollback reverses it.
plan=$(jq -cn --arg edge "$edge_config" --arg alias "$alias_config" '
  def common: {ssl_forced:true,hsts_enabled:true,hsts_subdomains:false,http2_support:true};
  def edge($d): {kind:"proxy-hosts",want:(common + {domain_names:[$d],forward_scheme:"http",
    forward_host:"games-edge",forward_port:8080,block_exploits:false,caching_enabled:false,
    allow_websocket_upgrade:true,access_list_id:0,advanced_config:$edge,locations:[]})};
  def host($d; $app; $port): {domain:$d,was:{kind:"proxy-hosts",forward_host:$app,forward_port:$port}} + edge($d);
  def alias($d; $old; $game): {domain:$d,was:{kind:"redirection-hosts",forward_domain_name:$old},
    kind:"redirection-hosts",want:(common + {domain_names:[$d],forward_scheme:"https",
    forward_domain_name:"games.danteb.com",forward_http_code:301,preserve_path:true,block_exploits:true,
    advanced_config:($alias | sub("GAME"; $game))})};
  [ {domain:"games.danteb.com",was:{kind:"redirection-hosts",forward_domain_name:"accounts.danteb.com"}}
      + edge("games.danteb.com"),
    host("skyjo.danteb.com"; "skyjo"; 80),
    host("sorry.danteb.com"; "sorry-game"; 80),
    host("pandemic.danteb.com"; "pandemic"; 80),
    host("stratego.danteb.com"; "stratego"; 80),
    host("fivecrowns.danteb.com"; "fivecrowns"; 80),
    host("flip7.danteb.com"; "flip7"; 80),
    host("rage.danteb.com"; "rage"; 80),
    alias("field-tactics.danteb.com"; "stratego.danteb.com"; "stratego"),
    alias("five-crowns.danteb.com"; "fivecrowns.danteb.com"; "fivecrowns"),
    host("accounts.danteb.com"; "accounts"; 8080) ]')
saved=${GAMES_ORIGIN_STATE:-null}
printf '%s' "$saved" | jq -e --argjson plan "$plan" '
  . == null or (.version == 1 and ([.hosts[].domain] == [$plan[].domain]))' >/dev/null ||
  die "The saved settings are not from this script"

# Prints [{domain,state,online,kind,id,settings}] in plan order. States:
# before, switched, absent, or other (someone else's settings).
survey() {
  proxies=$(request GET proxy-hosts) && redirects=$(request GET redirection-hosts) &&
    dead=$(request GET dead-hosts) || die "Cannot read the NPM hosts"
  printf '%s\n%s\n%s' "$proxies" "$redirects" "$dead" | jq -cs --argjson plan "$plan" --argjson saved "$saved" '
    def flag: . == true or . == 1;
    def settings: . as $row | (["domain_names","forward_scheme","forward_host","forward_port","forward_domain_name",
        "forward_http_code","certificate_id","access_list_id","advanced_config"] | map(select($row[.] != null)
        | {key:.,value:$row[.]}) | from_entries)
      + (["preserve_path","ssl_forced","hsts_enabled","hsts_subdomains","trust_forwarded_proto","http2_support",
        "block_exploits","caching_enabled","allow_websocket_upgrade"] | map(select($row[.] != null)
        | {key:.,value:($row[.] | flag)}) | from_entries)
      + (if $row | has("locations") then {locations:($row.locations // [])} else {} end);
    ([.[0][] | . + {kind:"proxy-hosts"}] + [.[1][] | . + {kind:"redirection-hosts"}]
      + [.[2][] | . + {kind:"dead-hosts"}]) as $rows |
    [$plan[] | . as $p | ($saved.hosts // [] | map(select(.domain == $p.domain)) | .[0]) as $s |
      [$rows[] | select(.domain_names | index($p.domain))] as $found |
      if $found == [] then {domain:$p.domain,state:"absent",online:false} else
      ($found[0] | settings) as $now | $found[0].kind as $kind |
      {domain:$p.domain,kind:$kind,id:$found[0].id,settings:$now,
       online:(($found[0].enabled | flag) and ($found[0].meta.nginx_online | flag)),
       state:(if ($found | length) != 1 or $now.domain_names != [$p.domain] then "other"
         elif $kind == $p.kind and all($p.want | keys[]; $now[.] == $p.want[.]) then "switched"
         elif $s != null then (if $kind == $s.kind and $now == $s.settings then "before" else "other" end)
         elif $kind == $p.was.kind and all($p.was | del(.kind) | keys[]; $now[.] == $p.was[.]) then "before"
         else "other" end)} end]'
}
report() { printf '%s' "$1" | jq -r '.[] | .domain + ": " + .state + (if .online then "" else " (not online)" end)'; }
field() { printf '%s' "$1" | jq -c --arg d "$2" ".[] | select(.domain == \$d) | $3"; }

now=$(survey) || exit 1
case "$mode" in
  --check)
    report "$now"
    printf '%s' "$now" | jq -e 'all(.[]; .online and (.state == "before" or .state == "switched"))' >/dev/null ||
      die "Some hosts are not as expected"
    exit 0 ;;
  snapshot)
    printf '%s' "$now" | jq -e 'all(.[]; .state == "before" and .online)' >/dev/null ||
      { report "$now" >&2; die "Refusing: every host must have its expected old settings"; }
    printf '%s' "$now" | jq '{version:1,hosts:map({domain,kind,id,settings})}'
    exit 0 ;;
  --apply|--rollback) ;;
  *) die "$usage" ;;
esac
[ "$saved" != null ] || die "No saved settings"

# Every host now uses the same wildcard certificate; keep it.
certificate=$(printf '%s' "$saved" | jq -er '[.hosts[].settings.certificate_id] | unique |
  select(length == 1) | .[0] | select(. > 0)') || die "The saved hosts do not share one certificate"
request GET "certificates/$certificate" | jq -e '.domain_names | index("*.danteb.com") != null' >/dev/null ||
  die "Certificate $certificate is not the *.danteb.com wildcard"

# Check all of them before writing any. A missing host is one this script was
# replacing when it stopped.
printf '%s' "$now" | jq -e --argjson plan "$plan" '
  all(.[]; . as $h | .state == "before" or .state == "switched" or
    (.state == "absent" and any($plan[]; .domain == $h.domain and .kind != .was.kind)))' >/dev/null ||
  { report "$now" >&2; die "Refusing: a host has settings from elsewhere. Nothing was changed"; }

if [ "$mode" = --apply ]; then goal=switched; order='.[].domain'; else goal=before; order='reverse | .[].domain'; fi
for domain in $(printf '%s' "$plan" | jq -r "$order"); do
  if [ "$(field "$now" "$domain" "[.state,.online]")" = "[\"$goal\",true]" ]; then
    echo "$domain: already done"
    continue
  fi
  if [ "$mode" = --apply ]; then
    kind=$(field "$plan" "$domain" .kind | jq -r .)
    body=$(field "$plan" "$domain" ".want + {certificate_id:$certificate}")
  else
    kind=$(printf '%s' "$saved" | jq -r --arg d "$domain" '.hosts[] | select(.domain == $d) | .kind')
    body=$(printf '%s' "$saved" | jq -c --arg d "$domain" '.hosts[] | select(.domain == $d) | .settings')
  fi
  old_kind=$(field "$now" "$domain" '.kind // ""' | jq -r .)
  old_id=$(field "$now" "$domain" '.id // ""' | jq -r .)
  if [ "$old_kind" = "$kind" ]; then
    request PUT "$kind/$old_id" "$body" >/dev/null || die "NPM refused $domain; see it in NPM, then repeat $mode"
  else
    # NPM allows one host per name, so a redirect must go before a proxy can come.
    if [ -n "$old_id" ]; then
      request DELETE "$old_kind/$old_id" >/dev/null || die "NPM did not delete the old $domain"
    fi
    request POST "$kind" "$(printf '%s' "$body" | jq -c '. + {meta:{letsencrypt_agree:false,dns_challenge:false}}')" >/dev/null ||
      die "$domain is missing; repeat $mode now"
  fi
  now=$(survey) || exit 1
  [ "$(field "$now" "$domain" "[.state,.online]")" = "[\"$goal\",true]" ] ||
    die "NPM did not confirm $domain. Repeat $mode, or use --rollback"
  echo "$domain: done"
done
