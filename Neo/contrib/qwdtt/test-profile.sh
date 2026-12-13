#!/bin/sh
set -eu
bin=${1:?pass a native client built with build-client.sh}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
p="$tmp/test.json"
umask 077
printf '%s\n' '{"peer":"vpn.example.test:443","hashes":"fake-test","password":"fake-password"}' > "$p"
check() { "$bin" -neo-profile "$p" -neo-check-profile; }
check
chmod 644 "$p"
if check 2>"$tmp/error"; then exit 1; fi
grep -q 'mode 0600' "$tmp/error"
chmod 600 "$p"
printf '%s\n' '{}' >> "$p"
if check 2>"$tmp/error"; then exit 1; fi
grep -q 'trailing profile data' "$tmp/error"
printf '%s\n' '{"peer":"vpn.example.test:65536","hashes":"fake-test","password":"fake-password"}' > "$p"
if check 2>"$tmp/error"; then exit 1; fi
grep -q 'profile requires' "$tmp/error"
! grep -q 'fake-password' "$tmp/error"
echo 'Profile tests: 4 passed'
