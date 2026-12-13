#!/bin/sh
# Opt-in Entware boot hook for the preview-2 binaries.
(
set -eu
export PATH=/opt/bin:/opt/sbin:/bin:/sbin:/usr/bin:/usr/sbin
umask 077
p=/opt/neo-x/preview-2
hook=/opt/etc/init.d/S99neo-x-preview
pidfile=$p/neo-autostart.pid
die() { printf '%s\n' "$*" >&2; exit 1; }
owned() {
 case "${1:-}" in ''|*[!0-9]*) return 1;; esac
 [ "$1" -gt 1 ] && [ "$(readlink "/proc/$1/exe" 2>/dev/null || :)" = "$p/hrneo" ]
}
pid_read() { [ ! -r "$pidfile" ] || cat "$pidfile"; }
start() {
 [ -f "$p/.neo-x-preview-2" ] && [ -x "$p/neo-x" ] &&
 [ -x "$p/hrneo" ] && [ -r "$p/hrneo.conf" ] || die 'Neo preview 2 not installed'
 for tool in netstat nohup ip pidof; do
  command -v "$tool" >/dev/null || die "Missing $tool"
 done
 i=0
 while [ -z "$(ip -4 -o addr show dev br0 2>/dev/null || :)" ]; do
  [ "$i" -lt 20 ] || die 'br0 has no IPv4 address'
  i=$((i+1)); sleep 1
 done
 "$p/neo-x" panel-start || die 'HRWeb startup failed; Neo was not started'
 pid=$(pid_read)
 if owned "$pid"; then printf '%s\n' 'Neo already running'; return 0; fi
 if pidof hrneo >/dev/null 2>&1 || [ -S /var/run/hrneo.sock ]; then
  die 'An existing Neo instance or socket was found; left untouched'
 fi
 nohup "$p/hrneo" --config "$p/hrneo.conf" --autoStart true --GlobalRouting false \
  </dev/null >>"$p/neo-autostart.log" 2>&1 &
 pid=$!
 sleep 2
 owned "$pid" || die "Neo startup failed; see $p/neo-autostart.log"
 printf '%s\n' "$pid" > "$pidfile"
 printf '%s\n' 'Neo process started; qWDTT was not started'
}
stop() {
 pid=$(pid_read)
 if owned "$pid"; then kill "$pid" && rm -f -- "$pidfile"; fi
 "$p/neo-x" panel-stop
}
[ "$(id -u)" = 0 ] || die 'Run in the router SSH shell as root'
case "${1:-}" in
 install)
  [ -x /opt/etc/init.d/rc.unslung ] || die 'Entware rc.unslung is not executable; autostart not installed'
  if [ -e "$hook" ] || [ -L "$hook" ]; then
   [ ! -L "$hook" ] && cmp -s "$0" "$hook" || die "Existing $hook was left untouched"
   start
  else
   tmp=$(mktemp /opt/etc/init.d/.neo-x-boot.XXXXXX)
   trap 'rm -f -- "$tmp"' EXIT
   trap 'exit 1' HUP INT TERM
   cp "$0" "$tmp"
   chmod 700 "$tmp"
   start
   ln "$tmp" "$hook" || die "Unable to install $hook"
  fi
  printf 'Entware boot hook installed: %s\n' "$hook"
  ;;
 start) start ;;
 stop) stop ;;
 *) die 'Usage: neo-x-autostart.sh {install|start|stop}' ;;
esac
)
