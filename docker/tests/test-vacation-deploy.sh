#!/bin/sh
# Run on Linux with bash, util-linux script, and jq; no live Docker calls.
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bin" "$work/config"
export TEST_CONFIG="$work/config" TEST_RESTARTS="$work/restarts" TEST_HOSTS="$work/hosts.json"
export PATH="$work/bin:$PATH"
export SHELL
SHELL=$(command -v bash)

cat > "$work/bin/docker" <<'EOF'
#!/bin/sh
set -eu
case "$1" in
  inspect)
    case "$3" in
      *Mounts*) printf '%s\n' "$TEST_CONFIG" ;;
      *Health*) echo healthy ;;
      *) exit 2 ;;
    esac ;;
  exec)
    cat >/dev/null
    printf 'Digest: $argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA\n' ;;
  restart)
    n=$(cat "$TEST_RESTARTS" 2>/dev/null || echo 0)
    n=$((n + 1))
    echo "$n" > "$TEST_RESTARTS"
    if [ "${TEST_FAIL_RESTART_ONCE:-0}" = 1 ] && [ "$n" = 1 ]; then exit 1; fi ;;
  *) exit 2 ;;
esac
EOF
cat > "$work/bin/sleep" <<'EOF'
#!/bin/sh
exit 0
EOF
cat > "$work/bin/curl" <<'EOF'
#!/bin/sh
set -eu
case "$*" in
  */api/tokens*) printf '{"token":"fixture"}\n' ;;
  *'-X PUT '*/api/nginx/proxy-hosts/*)
    for body; do :; done
    jq -cn --arg url "$4" --argjson body "$body" '{url:$url,body:$body}' >> "$TEST_PUTS"
    online=true
    [ "$(($(wc -l < "$TEST_PUTS")))" -gt "${TEST_PUT_FAIL:-0}" ] || online=false
    printf '{"enabled":1,"meta":{"nginx_online":%s}}\n' "$online" ;;
  */api/nginx/proxy-hosts*) cat "$TEST_HOSTS" ;;
  *) echo "Unexpected request" >&2; exit 2 ;;
esac
EOF
chmod +x "$work/bin/docker" "$work/bin/sleep" "$work/bin/curl"

fixture() {
  printf 'users:\n%salicexnew:\n%s%sdisabled: false\n' "$1" "$1" "$1" > "$TEST_CONFIG/users_database.yml"
  cp "$TEST_CONFIG/users_database.yml" "$work/original"
  echo 0 > "$TEST_RESTARTS"
}
add_user() {
  printf 'alice.new\nExample User\nfixture@example.invalid\nfixture-password\nfixture-password\n' |
    script -qec "bash '$root/docker/scripts/authelia-add-user.sh' vacation" /dev/null > "$work/output" 2>&1
}
for indent in '  ' '    '; do
  fixture "$indent"
  add_user || { cat "$work/output"; exit 1; }
  grep -Fqx "${indent}alice.new:" "$TEST_CONFIG/users_database.yml"
  grep -Fqx "${indent}alicexnew:" "$TEST_CONFIG/users_database.yml"
  grep -Fqx "${indent}${indent}${indent}- vacation" "$TEST_CONFIG/users_database.yml"
  cp "$TEST_CONFIG/users_database.yml" "$work/saved"
  if add_user; then echo 'Existing account was not rejected' >&2; exit 1; fi
  cmp "$work/saved" "$TEST_CONFIG/users_database.yml"
  [ "$(cat "$TEST_RESTARTS")" = 1 ]
done
fixture '    '
export TEST_FAIL_RESTART_ONCE=1
if add_user; then echo 'Failed restart was not reported' >&2; exit 1; fi
cmp "$work/original" "$TEST_CONFIG/users_database.yml"
[ "$(cat "$TEST_RESTARTS")" = 2 ]
unset TEST_FAIL_RESTART_ONCE

# The original route, created before the home-screen icons were made public.
legacy='include /snippets/authelia-location.conf;
location / {
    include /snippets/proxy.conf;
    include /snippets/authelia-authrequest.conf;
    proxy_pass $forward_scheme://$server:$port;
}'
# The next route, which only exposed the PwC plan's icons.
pwc_icons='include /snippets/authelia-location.conf;
location ~ ^/(apple-touch-icon\.png|icon\.svg|icon-(192|512)\.png)$ {
    limit_except GET { deny all; }
    include /snippets/proxy.conf;
    proxy_pass $forward_scheme://$server:$port$uri;
}
location / {
    include /snippets/proxy.conf;
    include /snippets/authelia-authrequest.conf;
    proxy_pass $forward_scheme://$server:$port;
}'
export NPM_HOST=fixture NPM_PORT=81 NPM_EMAIL=fixture@example.invalid NPM_PASSWORD=fixture
export VACATION_PROXY_INNER=apply TEST_PUTS="$work/puts"
proxy_fixture() { # enabled, ssl_forced, scheme, advanced config
  jq -n --arg config "$4" --argjson enabled "$1" --argjson forced "$2" --arg scheme "$3" '[
    {id:7,domain_names:["vacation.danteb.com"],forward_host:"vacation-planner",forward_port:8080,
     forward_scheme:$scheme,advanced_config:$config,enabled:$enabled,ssl_forced:$forced,
     certificate_id:1,meta:{nginx_online:true}}
  ]' > "$TEST_HOSTS"
}
run_proxy() {
  : > "$TEST_PUTS"
  sh "$root/vacation-planner/setup-proxy.sh" > "$work/output" 2>&1
}
puts() { wc -l < "$TEST_PUTS" | tr -d ' '; }

for old in "$legacy" "$pwc_icons"; do
  proxy_fixture true true http "$old"
  run_proxy || { cat "$work/output"; exit 1; }
  grep -q 'icons are public' "$work/output"
  [ "$(puts)" = 1 ]
  jq -e '(.url | endswith("/api/nginx/proxy-hosts/7")) and (.body | keys == ["advanced_config"])' "$TEST_PUTS" >/dev/null
done
config=$(jq -r .body.advanced_config "$TEST_PUTS")
[ "$config" = "$(printf '%s' "$pwc_icons" | sed 's#location ~ ^/(apple#location ~ ^/(microsoft/)?(apple#')" ]
for enabled in true 1; do
  proxy_fixture "$enabled" "$enabled" http "$config"
  run_proxy
  grep -q 'already configured' "$work/output"
  [ "$(puts)" = 0 ]
done
for current in "$config" "$legacy" "$pwc_icons"; do
  for bad in disabled plaintext wrong-scheme; do
    case "$bad" in
      disabled) proxy_fixture 0 1 http "$current" ;;
      plaintext) proxy_fixture 1 0 http "$current" ;;
      wrong-scheme) proxy_fixture 1 1 https "$current" ;;
    esac
    if run_proxy; then
      echo "Unexpected $bad proxy accepted" >&2; exit 1
    fi
    grep -q 'refusing to overwrite' "$work/output"
    [ "$(puts)" = 0 ]
  done
done
for old in "$legacy" "$pwc_icons"; do
  for fail in 1 2; do
    proxy_fixture 1 1 http "$old"
    export TEST_PUT_FAIL=$fail
    if run_proxy; then echo 'Rejected proxy update was not reported' >&2; exit 1; fi
    [ "$(puts)" = 2 ]
    [ "$(jq -sr '.[1].body.advanced_config' "$TEST_PUTS")" = "$old" ]
    case "$fail" in
      1) grep -q 'previous config is restored' "$work/output" ;;
      2) grep -q 'could not be restored' "$work/output" ;;
    esac
  done
done
unset TEST_PUT_FAIL
echo 'Vacation account and proxy deployment regressions passed.'
