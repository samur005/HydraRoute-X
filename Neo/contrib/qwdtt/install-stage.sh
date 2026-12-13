#!/bin/sh
set -eu
[ "$(id -u)" = 0 ] || { echo "A root shell is required"; exit 1; }
[ "$(uname -m)" = aarch64 ] || { echo "ARM64 is required"; exit 1; }
[ -c /dev/net/tun ] || { echo "TUN not available"; exit 1; }
[ -x /opt/neo-preview/hrneo ] || { echo "Base Neo is missing"; exit 1; }
dst=/opt/neo-preview/qwdtt
[ ! -e "$dst" ] && [ ! -L "$dst" ] || { echo "Staging directory already exists; no changes made"; exit 1; }
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
"$here/hrneo-tun2socks" --version
umask 077
mkdir "$dst"
for name in hrneo-qwdtt hrneo-tun2socks qwdtt-tun.sh profile.example.json; do
 cp "$here/$name" "$dst/$name"
done
chmod 700 "$dst/hrneo-qwdtt" "$dst/hrneo-tun2socks" "$dst/qwdtt-tun.sh"
echo "CUDY_QWDTT_STAGED_NO_START"
