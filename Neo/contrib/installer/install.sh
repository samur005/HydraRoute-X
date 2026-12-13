#!/bin/sh
set -eu
export PATH=/opt/bin:/opt/sbin:/bin:/sbin:/usr/bin:/usr/sbin
prefix=/opt/neo-x
dst=$prefix/preview-2
release=https://github.com/samur005/HydraRoute-X/releases/download/neo-x-installer-preview.2
feed=https://ground-zerro.github.io/release/keenetic
panel=0
case "${1:-}" in
  '') ;;
  --start-panel) panel=1 ;;
  *) echo 'Usage: install.sh [--start-panel]' >&2; exit 2 ;;
esac
die() { echo "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die 'Run in the Keenetic Linux shell as root'
[ -x /opt/bin/opkg ] || die 'Entware not available in /opt'
[ -c /dev/net/tun ] || die 'TUN unavailable; nothing installed'
[ ! -L "$prefix" ] || die 'Installation prefix is a symlink; nothing changed'
for tool in tar sha256sum awk mktemp; do command -v "$tool" >/dev/null || die "Missing $tool"; done
case "$(uname -m)" in
 aarch64|arm64)
  arch=arm64; feed_arch=aarch64-k3.10; abi=aarch64-3.10
  neo_sha=128c82da1b0eb7de4898239eb7328c6898964d494b1094de09f0b17b9ff1b2f2
  web_sha=e8090338dd2c2caed63a730dcd2f0e2c0716cc9a9c8bd05542ff996368fa6f7b
  q_sha=1654997601e18dc4918ee10215fa6321feec1aaf9e1eb587044444946e3f8bcb
  ;;
 mips)
  arch=mips; feed_arch=mipssf-k3.4; abi=mips-3.4
  neo_sha=a2cf485a2e33331c2defd8787308d30195879fa9209d9427e68cd32f66ad4b72
  web_sha=f9530761b1b1b0e07879d13a30834fe216757a78d601356bd5f84294dc74eca7
  q_sha=938fd798ccc57db7509929acbbd9520afeda4e4930adfd6b70f963edabd8d6ca
  ;;
 *) die 'Unsupported CPU; nothing installed' ;;
esac
/opt/bin/opkg print-architecture | awk -v abi="$abi" '$1=="arch" && $2==abi {found=1} END{exit !found}' || die 'Entware ABI mismatch; nothing installed'
print_panel_summary() {
 state=$1
 lan=$(ip -4 -o addr show dev br0 2>/dev/null | awk 'NR==1 {sub(/\/.*/, "", $4); print $4}')
 case "$lan" in
  10.*|172.1[6-9].*|172.2[0-9].*|172.3[01].*|192.168.*)
   if [ "$state" = ready ]; then
    printf 'HRWeb: http://%s:2000/\n' "$lan"
   else
    printf 'HRWeb после запуска: http://%s:2000/\n' "$lan"
   fi
   ;;
  *) echo 'HRWeb: не удалось определить локальный IPv4-адрес br0.' ;;
 esac
 echo 'Логин: учётная запись Keenetic (обычно admin).'
 echo 'Пароль: текущий пароль этой учётной записи Keenetic; установщик его не выводит и не меняет.'
}
finish_panel() {
 if [ "$panel" != 1 ]; then
  echo 'Запуск HRWeb не запрошен.'
  print_panel_summary skipped
 elif "$dst/neo-x" panel-start; then
  print_panel_summary ready
 else
  echo 'Файлы установлены, но запуск HRWeb не подтверждён.' >&2
  [ ! -f "$dst/hrweb.log" ] || printf 'Журнал HRWeb: %s/hrweb.log\n' "$dst" >&2
  print_panel_summary failed
  return 1
 fi
}
if [ -e "$dst" ] || [ -L "$dst" ]; then
 [ ! -L "$dst" ] && [ -f "$dst/.neo-x-preview-2" ] && [ -x "$dst/neo-x" ] ||
  die 'Destination already exists and is not a verified installation; left unchanged'
 echo "Already installed: $dst"
 "$dst/neo-x" status
 finish_panel
 exit 0
fi
fetch() {
 if command -v curl >/dev/null 2>&1; then
  curl -fL --connect-timeout 10 --max-time 120 --proto '=https' --proto-redir '=https' "$1" -o "$2"
 elif command -v wget >/dev/null 2>&1; then
  wget -T 35 -O "$2" "$1"
 else
  die 'curl or wget is required'
 fi
 printf '%s  %s\n' "$3" "$2" | sha256sum -c -
}
umask 077
mkdir -p "$prefix"
lock="$prefix/.install-lock"
mkdir "$lock" || die 'Another install is running'
tmp=
cleanup() {
 if [ -n "$tmp" ]; then
  case "$tmp" in "$prefix"/.install.*) rm -rf -- "$tmp";; esac
 fi
 rmdir -- "$lock" 2>/dev/null || :
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
[ ! -e "$dst" ] && [ ! -L "$dst" ] || die 'Destination changed; left unchanged'
tmp=$(mktemp -d "$prefix/.install.XXXXXX")
mkdir "$tmp/ready"
echo "Downloading verified packages for $arch..."
fetch "$feed/$feed_arch/hrneo_3.24.2-1_${abi}.ipk" "$tmp/neo.ipk" "$neo_sha"
fetch "$feed/$feed_arch/hrweb_1.68.0-1_${abi}.ipk" "$tmp/web.ipk" "$web_sha"
fetch "$release/neo-qwdtt-$arch.tar.gz" "$tmp/qwdtt.tgz" "$q_sha"
# Extract exactly the expected executable members; don't run upstream package hooks.
tar -xzOf "$tmp/neo.ipk" ./data.tar.gz > "$tmp/neo-data.tgz"
tar -xzOf "$tmp/web.ipk" ./data.tar.gz > "$tmp/web-data.tgz"
tar -xzOf "$tmp/neo-data.tgz" ./opt/bin/hrneo > "$tmp/ready/hrneo"
tar -xzOf "$tmp/web-data.tgz" ./opt/bin/hrweb > "$tmp/ready/hrweb"
tar -xzf "$tmp/qwdtt.tgz" -C "$tmp"
mv "$tmp/neo-qwdtt" "$tmp/ready/qwdtt"
cp "$tmp/ready/qwdtt/neo-x.sh" "$tmp/ready/neo-x"
chmod 700 "$tmp/ready/hrneo" "$tmp/ready/hrweb" "$tmp/ready/neo-x"
chmod 700 "$tmp/ready/qwdtt/hrneo-qwdtt" "$tmp/ready/qwdtt/hrneo-tun2socks"
printf 'autoStart=false\n' > "$tmp/ready/hrneo.conf"
"$tmp/ready/hrneo" --version
"$tmp/ready/qwdtt/hrneo-tun2socks" --version
printf '%s\n' "$arch" > "$tmp/ready/.neo-x-preview-2"
[ ! -e "$dst" ] && [ ! -L "$dst" ] || die 'Destination changed; left unchanged'
mv "$tmp/ready" "$dst"
echo "Installed Neo, HRWeb and qWDTT in $dst. Routes and startup unchanged."
finish_panel
printf 'To import one qWDTT link privately: %s/neo-x import-qwdtt\n' "$dst"
