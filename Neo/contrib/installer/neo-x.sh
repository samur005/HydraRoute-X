#!/bin/sh
# Local controls. The installer does not change routing or start a VPN.
set -eu
export PATH=/opt/bin:/opt/sbin:/bin:/sbin:/usr/bin:/usr/sbin
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
profile="$here/qwdtt/profile.json"
pidfile="$here/hrweb.pid"
panel="$here/hrweb"
lan_ip() { ip -4 -o addr show dev br0 | awk 'NR==1 {sub(/\/.*/,"",$4); print $4}'; }
listeners() { netstat -lnt | awk '$1 ~ /^tcp/ && $4 ~ /:2000$/ {print $4}'; }
owned() {
 case "${1:-}" in ''|*[!0-9]*) return 1;; esac
 [ "$1" -gt 1 ] && [ "$(readlink "/proc/$1/exe" 2>/dev/null || :)" = "$panel" ]
}
panel_start() {
 command -v netstat >/dev/null && command -v nohup >/dev/null || {
  echo "Missing netstat or nohup; HRWeb not started" >&2; return 1; }
 ip=$(lan_ip)
 case "$ip" in 10.*|172.1[6-9].*|172.2[0-9].*|172.3[01].*|192.168.*) ;; *)
  echo "Private br0 address not found; HRWeb not started" >&2; return 1;; esac
 before=$(listeners)
 if [ -n "$before" ]; then
  if [ "$before" = "$ip:2000" ]; then printf 'Port already listening: http://%s:2000/ (left unchanged)\n' "$ip"; return; fi
  echo "Port 2000 has another listener; left unchanged" >&2; return 1
 fi
 umask 077
 # Nothing here changes firewall rules, WAN exposure settings, or Neo.
 GODEBUG=madvdontneed=1 nohup "$panel" </dev/null > "$here/hrweb.log" 2>&1 &
 pid=$!
 i=0
 while [ "$i" -lt 12 ] && kill -0 "$pid" 2>/dev/null; do
  current=$(listeners)
  if [ "$current" = "$ip:2000" ] && owned "$pid"; then
   printf '%s\n' "$pid" > "$pidfile"
   printf 'HRWeb: http://%s:2000/\n' "$ip"
   return
  fi
  [ -z "$current" ] || break
  i=$((i+1)); sleep 1
 done
 if owned "$pid"; then kill "$pid" 2>/dev/null || :; fi
 echo "HRWeb did not bind exclusively to the private LAN; not left running" >&2
 return 1
}
case "${1:-status}" in
 status)
  "$here/hrneo" --version
  "$here/qwdtt/hrneo-tun2socks" --version
  [ ! -f "$profile" ] || "$here/qwdtt/hrneo-qwdtt" -neo-profile "$profile" -neo-check-profile
  echo "Routing was not activated by the installer."
  ;;
 panel-start) panel_start ;;
 panel-stop)
  [ -r "$pidfile" ] || exit 0
  IFS= read -r pid < "$pidfile"
  owned "$pid" || { echo "No managed HRWeb process; left other services alone"; exit 1; }
  kill "$pid"
  rm -f -- "$pidfile"
  ;;
 import-qwdtt)
  [ -t 0 ] || { echo "Run in an interactive SSH terminal"; exit 1; }
  old=$(stty -g)
  trap 'stty "$old"; unset link' EXIT
  trap 'exit 1' HUP INT TERM
  printf 'Paste one qwdtt:// link (hidden), then press Enter: ' >&2
  stty -echo
  IFS= read -r link
  stty "$old"
  printf '\n' >&2
  printf '%s\n' "$link" | "$here/qwdtt/hrneo-qwdtt" --neo-import-link "$profile"
  unset link
  ;;
 run-qwdtt) shift; exec sh "$here/qwdtt/qwdtt-tun.sh" "$@" ;;
 *) echo "Usage: $0 {status|panel-start|panel-stop|import-qwdtt|run-qwdtt HTTPS_TEST_URL}" >&2; exit 2 ;;
esac
