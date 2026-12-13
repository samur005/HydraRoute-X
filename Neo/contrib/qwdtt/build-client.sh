#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
archive=${1:?pass upstream qWDTT v1.4.4 tar.gz}
case $archive in /*) ;; *) archive=$(pwd)/$archive;; esac
expected=3cadd92b0c8a974eaff6e75bf58932542e9e7822d92e2e2b835ba4d6d9d9b6ec
printf '%s  %s\n' "$expected" "$archive" | sha256sum -c -
output=${2:?pass a new output file path}
case $output in /*) ;; *) output=$(pwd)/$output;; esac
[ ! -e "$output" ] || { echo "Output already exists" >&2; exit 1; }
go_bin=${GO_BIN:-go}
src=$(mktemp -d)
trap 'rm -rf -- "$src"' EXIT
tar -xzf "$archive" -C "$src"
src_go="$src/proxy-turn-vk-android-1.4.4/go_client"
cp "$here/go.sum" "$src_go/go.sum"
cp "$here/router-profile.go" "$src_go/neo_profile.go"
python3 - "$src_go/main.go" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
needle='\tflag.Parse()\n'
assert s.count(needle)==1, 'unsupported qWDTT source'
s=s.replace(needle, '''    neoProfilePath := flag.String("neo-profile", "", "load a protected local HydraRoute Neo profile")
    neoCheckProfile := flag.Bool("neo-check-profile", false, "validate profile and exit without network")
    flag.Parse()
    if *neoProfilePath == "" {
        log.Fatal("a protected Neo profile is required")
    }
    profile, err := readNeoProfile(*neoProfilePath)
    if err != nil { log.Fatal(err) }
    if *neoCheckProfile { return }
    // Router mode is SOCKS5 TCP on loopback; no interactive verification is attempted.
    *connMode, *socksAddr, *captchaMode = "socks", "127.0.0.1:1821", "wv"
    *checkHashes, *pingOnly = false, false
    *peerAddr, *vkHash, *connPassword = profile.Peer, profile.Hashes, profile.Password
    if profile.Workers != 0 { *numW = profile.Workers }
    if profile.Obfs != "" { *obfsMode = profile.Obfs }
    *turnTCP, *noDTLS = profile.TurnTCP, profile.NoTLS
''')
entry='func main() {'
assert s.count(entry)==1
s=s.replace(entry,entry + """
    // This offline importer must run before the upstream stdin reader starts.
    if len(os.Args) > 1 && os.Args[1] == "--neo-import-link" {
        if len(os.Args) != 3 { log.Fatal("Usage: --neo-import-link NEW_PROFILE < link") }
        if err := importNeoLink(os.Args[2], os.Stdin); err != nil { log.Fatal(err) }
        fmt.Println("Private qWDTT profile saved. No tunnel started.")
        return
    }
""")
p.write_text(s)
PY
cd "$src_go"
CGO_ENABLED=0 GOOS=linux GOARCH="${NEO_GOARCH:-mips}" GOMIPS=softfloat GOTOOLCHAIN=local \
 "$go_bin" build -buildvcs=false -mod=readonly -trimpath -ldflags="-s -w" -o "$output" .
