#!/bin/sh
# Foreground preview; does not edit Neo, routing tables, firewall or autostart.
set -eu
[ "$#" -eq 1 ] || { echo "Usage: qwdtt-tun.sh https://YOUR-TEST-ENDPOINT" >&2; exit 2; }
probe=$1
case "$probe" in https://*) ;; *) echo "HTTPS probe required" >&2; exit 2;; esac
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -x "$here/hrneo-qwdtt" ] && [ -x "$here/hrneo-tun2socks" ]; then
 qwdtt="$here/hrneo-qwdtt"
 tun2socks="$here/hrneo-tun2socks"
 profile="$here/profile.json"
else
 qwdtt=/opt/bin/hrneo-qwdtt
 tun2socks=/opt/bin/hrneo-tun2socks
 profile=/opt/etc/HydraRoute/qwdtt/profile.json
fi
iface=qwdtt0
socks=127.0.0.1:1821
[ -c /dev/net/tun ] && [ -x "$qwdtt" ] && [ -x "$tun2socks" ] || {
 echo "Missing TUN or binaries" >&2; exit 1; }
"$qwdtt" -neo-profile "$profile" -neo-check-profile
[ ! -e "/sys/class/net/$iface" ] || { echo "TUN already exists" >&2; exit 1; }
# Refuse to use a loopback port owned by another process (IPv4 or IPv6 listener).
[ -r /proc/net/tcp ] || { echo "Cannot check local SOCKS port" >&2; exit 1; }
set -- /proc/net/tcp
[ ! -r /proc/net/tcp6 ] || set -- "$@" /proc/net/tcp6
if awk '$2 ~ /:071D$/ && $4 == "0A" { found=1 } END { exit !found }' "$@"; then
 echo "SOCKS port 1821 already in use" >&2; exit 1
fi
qpid= tpid=
cleanup() {
  [ -z "$tpid" ] || kill "$tpid" 2>/dev/null || :
  [ -z "$qpid" ] || kill "$qpid" 2>/dev/null || :
  [ -z "$tpid" ] || wait "$tpid" 2>/dev/null || :
  [ -z "$qpid" ] || wait "$qpid" 2>/dev/null || :
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
"$qwdtt" -neo-profile "$profile" </dev/null >/dev/null 2>&1 &
qpid=$!
i=0
while ! curl --noproxy "" --socks5-hostname "$socks" --proto '=https' --max-time 4 -fsS -o /dev/null -- "$probe" 2>/dev/null; do
 i=$((i+1))
 [ "$i" -lt 12 ] && kill -0 "$qpid" 2>/dev/null || {
  echo "qWDTT HTTPS readiness failed. Check profile or interactive verification." >&2; exit 1; }
 sleep 1
done
"$tun2socks" --device "tun://$iface" --proxy "socks5://$socks" </dev/null &
tpid=$!
i=0
while [ ! -e "/sys/class/net/$iface" ]; do
 i=$((i+1))
 [ "$i" -lt 10 ] && kill -0 "$tpid" 2>/dev/null || { echo "TUN not created" >&2; exit 1; }
 sleep 1
done
ip link set dev "$iface" mtu 1280 up
echo "qwdtt0 ready; Neo settings were not changed"
while kill -0 "$qpid" 2>/dev/null && kill -0 "$tpid" 2>/dev/null; do sleep 2; done
echo "qWDTT or tun2socks stopped" >&2
exit 1
