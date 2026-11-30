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

config='include /snippets/authelia-location.conf;
location / {
    include /snippets/proxy.conf;
    include /snippets/authelia-authrequest.conf;
    proxy_pass $forward_scheme://$server:$port;
}'
export NPM_HOST=fixture NPM_PORT=81 NPM_EMAIL=fixture@example.invalid NPM_PASSWORD=fixture
export VACATION_PROXY_INNER=apply
proxy_fixture() {
  jq -n --arg config "$config" --argjson enabled "$1" --argjson forced "$2" --arg scheme "$3" '[
    {domain_names:["vacation.danteb.com"],forward_host:"vacation-planner",forward_port:8080,
     forward_scheme:$scheme,advanced_config:$config,enabled:$enabled,ssl_forced:$forced,
     certificate_id:1,meta:{nginx_online:true}}
  ]' > "$TEST_HOSTS"
}
for enabled in true 1; do
  proxy_fixture "$enabled" "$enabled" http
  sh "$root/vacation-planner/setup-proxy.sh" > "$work/output" 2>&1
  grep -q 'already configured' "$work/output"
done
for bad in disabled plaintext wrong-scheme; do
  case "$bad" in
    disabled) proxy_fixture 0 1 http ;;
    plaintext) proxy_fixture 1 0 http ;;
    wrong-scheme) proxy_fixture 1 1 https ;;
  esac
  if sh "$root/vacation-planner/setup-proxy.sh" > "$work/output" 2>&1; then
    echo "Unexpected $bad proxy accepted" >&2; exit 1
  fi
  grep -q 'refusing to overwrite' "$work/output"
done
echo 'Vacation account and proxy deployment regressions passed.'
