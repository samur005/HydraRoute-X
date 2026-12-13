#!/usr/bin/env python3
"""Offline Remnawave subscription inventory and private qWDTT profile export."""
import argparse
import base64
import collections
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, unquote, urlsplit

LIMIT = 1024 * 1024
LINKS = {
    "qwdtt": "qWDTT", "wdtt": "qWDTT", "vpn": "AmneziaWG", "awg": "AmneziaWG",
    "naive": "Naive", "naive+https": "Naive", "naive+quic": "Naive",
    "mieru": "Mieru", "mierus": "Mieru", "anytls": "AnyTLS", "ss": "Shadowsocks",
    "vless": "VLESS", "hysteria2": "Hysteria", "hy2": "Hysteria", "hysteria": "Hysteria",
    "olcrtc": "OLCRTC", "http2": "HTTP/2", "trojan": "Trojan", "vmess": "VMess",
    "tuic": "TUIC",
}
SCHEME = re.compile(r"^([a-z][a-z0-9+.-]*):(?://)?", re.I)

def parse_body(raw, select="qWDTT"):
    if len(raw) > LIMIT:
        raise ValueError("subscription exceeds 1 MiB")
    text = raw.decode("utf-8-sig").strip()
    if text.startswith(("[", "{")):
        data = json.loads(text)
        xs = data if isinstance(data, list) else [data]
        result = collections.Counter()
        for profile in xs:
            if not isinstance(profile, dict) or not isinstance(profile.get("outbounds", []), list):
                raise ValueError("invalid Xray config")
            for outbound in profile.get("outbounds", []):
                if not isinstance(outbound, dict):
                    raise ValueError("invalid Xray outbound")
                proto = outbound.get("protocol")
                if isinstance(proto, str) and proto.lower() in LINKS:
                    result[LINKS[proto.lower()]] += 1
        return "Xray JSON outbounds", result, []
    if not any(SCHEME.match(x.strip()) for x in text.splitlines()):
        payload = "".join(text.split())
        text = base64.b64decode(payload + "=" * (-len(payload) % 4), altchars=b"-_", validate=True).decode("utf-8-sig")
    result, qwdtt = collections.Counter(), []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = SCHEME.match(line)
        proto = match.group(1).lower() if match else ""
        name = LINKS.get(proto, "unknown")
        result[name] += 1
        if name == select:
            qwdtt.append(line)
    if not result:
        raise ValueError("empty link feed")
    return "link profiles", result, qwdtt

def parse_qwdtt(link):
    proto = SCHEME.match(link).group(1).lower()
    values = {}
    if proto == "qwdtt":
        _, sep, query = link.partition("?")
        if not sep:
            raise ValueError("qWDTT link has no query")
        pairs = parse_qs(query.split("#", 1)[0], keep_blank_values=True, max_num_fields=40, errors="strict")
        for key, entries in pairs.items():
            key = key.lower()
            if key in values or len(entries) != 1:
                raise ValueError("duplicate qWDTT field")
            values[key] = entries[0]
    else:
        body = link.split("://", 1)[1].split("#", 1)[0].rstrip("/")
        parts = body.split(":")
        if len(parts) < 6:
            raise ValueError("invalid legacy WDTT link")
        values = {"peer": parts[0] + ":" + parts[1], "pass": ":".join(parts[4:-1]), "hashes": parts[-1]}

    def pick(*keys):
        return next((values[k] for k in keys if k in values), "")

    peer = pick("peer", "server", "host")
    host, _, port = peer.rpartition(":")
    if not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:.]+\])", host) or not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("invalid qWDTT peer")
    hashes = pick("hashes", "hash", "vk").strip()
    pwd = pick("pass", "password", "psk")
    if not hashes or not pwd.strip() or any(c in hashes + pwd for c in "\r\n\x00"):
        raise ValueError("missing or invalid qWDTT credentials")
    workers = int(pick("workers", "n") or "0")
    if not 0 <= workers <= 108:
        raise ValueError("invalid worker count")
    obfs = pick("obfs").lower()
    if obfs not in {"", "audio", "video"}:
        raise ValueError("invalid qWDTT obfuscation mode")
    return {"peer": peer, "hashes": hashes, "password": pwd, "workers": workers, "obfs": obfs,
            "turn_tcp": pick("turntcp", "turn-tcp").lower() in {"1", "true"},
            "no_tls": pick("notls").lower() in {"1", "true"}}

def singbox_profile(line):
    u = urlsplit(line)
    if not u.hostname or not u.username or u.port == 0:
        raise ValueError("invalid remote link")
    if u.path not in ("", "/"):
        raise ValueError("unsupported transport path")
    args = parse_qs(u.query, keep_blank_values=True, max_num_fields=24)
    if any(len(x) != 1 for x in args.values()):
        raise ValueError("duplicate link parameter")
    opt = {k: v[0] for k, v in args.items()}
    contrast = False
    o = {"tag":"selected", "server":u.hostname}
    if u.scheme == "anytls":
        if u.password is not None or set(opt) - {"sni","security","insecure","allowInsecure","alpn"} or opt.get("security","tls") not in {"","tls"}:
            raise ValueError("unsupported AnyTLS parameters")
        o.update(type="anytls", server_port=u.port or 443, password=unquote(u.username))
        o["tls"] = {"enabled":True, "server_name":opt.get("sni") or u.hostname}
        if opt.get("alpn"):
            o["tls"]["alpn"] = [s for s in opt["alpn"].split(",") if s]
        contrast = any(opt.get(k,"").lower() in {"1","true"} for k in ("insecure","allowInsecure"))
    elif u.scheme == "ss":
        if opt or u.port is None:
            raise ValueError("unsupported Shadowsocks plugin or missing port")
        user = unquote(u.username)
        if u.password is not None:
            method, password = user, unquote(u.password)
        else:
            d = base64.b64decode(user + "=" * (-len(user) % 4), altchars=b"-_",validate=True).decode()
            method, sep, password = d.partition(":")
            if not sep:
                raise ValueError("invalid SIP002 credentials")
        if method not in {"aes-128-gcm","aes-192-gcm","aes-256-gcm","chacha20-ietf-poly1305","xchacha20-ietf-poly1305", "2022-blake3-aes-128-gcm","2022-blake3-aes-256-gcm","2022-blake3-chacha20-poly1305"}:
            raise ValueError("unsupported Shadowsocks encryption")
        o.update(type="shadowsocks", server_port=u.port, method=method, password=password)
    else:
        raise ValueError("unsupported sing-box format")
    if not o["password"] or any(c in o["password"] for c in "\r\n\x00"):
        raise ValueError("invalid credentials")
    return {"log":{"level":"warn"},
            "dns":{"servers":[{"type":"local","tag":"local-dns"}]},
            "inbounds":[{"type":"socks","tag":"neo-loopback","listen":"127.0.0.1","listen_port":1822}],
            "outbounds":[o],"route":{"final":"selected","default_domain_resolver":"local-dns"}}, contrast

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, help="subscription response file; omit to read stdin")
    p.add_argument("--qwdtt-index", type=int, help="1-based index among qWDTT entries only")
    p.add_argument("--sing-box", choices=("AnyTLS","Shadowsocks"), help="export loopback sing-box profile")
    p.add_argument("--index", type=int, default=1, help="1-based index for the selected sing-box protocol")
    p.add_argument("--out", type=Path, help="new local profile file; never overwritten")
    a = p.parse_args(argv)
    if a.qwdtt_index is not None and a.sing_box or (a.qwdtt_index is not None or a.sing_box is not None) != (a.out is not None):
        p.error("select either --qwdtt-index or --sing-box, together with --out")
    contrast = False
    try:
        if a.input:
            with a.input.open("rb") as f:
                raw = f.read(LIMIT+1)
        else:
            raw = sys.stdin.buffer.read(LIMIT+1)
        kind, counts, links = parse_body(raw)
        if a.out:
            if a.sing_box:
                _, _, matches = parse_body(raw, select=a.sing_box)
                if not 1 <= a.index <= len(matches):
                    p.error("selected profile is absent; provide the link view")
                obj, contrast = singbox_profile(matches[a.index-1])
            else:
                if not 1 <= a.qwdtt_index <= len(links):
                    p.error("qWDTT index out of range; provide the link view")
                obj = parse_qwdtt(links[a.qwdtt_index-1])
            text = json.dumps(obj, ensure_ascii=False) + "\n"
            if len(text.encode()) > 16384:
                p.error("generated profile too large")
            # Refuse symlinks/existing files, use a private file from the first byte.
            fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
    except (OSError, ValueError, UnicodeError):
        p.error("invalid input or inaccessible file; no subscription contents were printed")
    print(kind + ": " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    if a.out:
        print("Private profile exported locally. No tunnel started.")
        if contrast:
            print("Certificate verification remains on; feed requested an insecure override.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
