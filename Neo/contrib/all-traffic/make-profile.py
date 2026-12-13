#!/usr/bin/env python3
"""Create an isolated Neo all-public-destination profile. Never contacts a router."""
import argparse
import ipaddress as ip
from pathlib import Path
import re
import sys

# Base IPv6 allocation is global unicast; local, link-local and multicast are
# outside it. A routed global LAN prefix must still be excluded explicitly.
BASE = {4: ip.ip_network("0.0.0.0/0"), 6: ip.ip_network("2000::/3")}
SPECIAL = tuple(map(ip.ip_network, (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
    "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24",
    "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
    "2001:db8::/32", "3fff::/20",
)))

def public_ranges(excluded):
    entries = []
    for version, base in BASE.items():
        cuts = ip.collapse_addresses(n for n in (*SPECIAL, *excluded) if n.version == version)
        remaining = [base]
        for cut in cuts:
            keep = []
            for part in remaining:
                if not part.overlaps(cut):
                    keep.append(part)
                elif not part.subnet_of(cut):
                    keep.extend(part.address_exclude(cut))
            remaining = keep
        if not remaining:
            raise ValueError(f"exclusions removed all IPv{version} public destinations")
        entries.extend(sorted(remaining, key=lambda n: (int(n.network_address), n.prefixlen)))
    if len(entries) > 1024:
        raise ValueError("profile would exceed 1024 CIDRs; aggregate exclusions")
    return entries

def parse_network(raw):
    try:
        return ip.ip_network(raw, strict=False)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected IP or CIDR") from exc

def fragment(directory, target, kind, flags):
    return (
        "CIDR=true\n"
        f"CIDRfile={directory}/ip.list\n"
        f"watchlistPath={directory}/domain.conf\n"
        f"PolicyOrder={target}\n"
        f"DirectRouteEnabled={'true' if kind == 'interface' else 'false'}\n"
        f"ForceInterface={target if kind == 'interface' else ''}\n"
        f"GlobalRouting={'true' if flags else 'false'}\n"
        "ConntrackFlush=false\n"
    )

def run(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", required=True, help="existing full IP VPN target (not qwdtt0)")
    p.add_argument("--kind", choices=("policy", "interface"), required=True)
    p.add_argument("--lan", action="append", type=parse_network, required=True,
                   help="all connected LAN prefixes; must cover IPv4 and IPv6")
    p.add_argument("--exclude", action="append", type=parse_network, default=[],
                   help="VPN endpoints, public router IPs and other local exceptions")
    p.add_argument("--override-device-policies", action="store_true",
                   help="request Neo GlobalRouting; requires Keenetic PPE")
    p.add_argument("--staged-path", default="/opt/etc/HydraRoute/all-traffic")
    p.add_argument("--out", type=Path, required=True, help="new local directory only")
    a = p.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,30}", a.target):
        p.error("invalid target; use 1–31 ASCII letters, digits, dot, underscore or hyphen")
    if a.target.lower().startswith("qwdtt"):
        p.error("qWDTT SOCKS preview cannot route all traffic (no UDP/IPv6)")
    if a.kind == "interface" and (len(a.target) > 15 or a.target.endswith("X")):
        p.error("invalid Linux interface name or Neo wildcard suffix")
    if {n.version for n in a.lan} != {4, 6}:
        p.error("provide both IPv4 and IPv6 LAN prefixes; include any delegated global IPv6 LAN")
    if not re.fullmatch(r"/opt/etc/HydraRoute/[A-Za-z0-9_.-]+", a.staged_path) or a.staged_path.endswith(("/.", "/..")):
        p.error("staged path must be a new named directory under /opt/etc/HydraRoute")
    if not a.exclude:
        p.error("provide at least one --exclude for VPN endpoints or public router addresses")
    try:
        cidrs = public_ranges(a.lan + a.exclude)
    except ValueError as exc:
        p.error(str(exc))
    # Exclusively reserve the destination; never overwrite existing router or project files.
    try:
        a.out.mkdir(mode=0o700)
    except OSError as exc:
        p.error(str(exc))
    files = ("ip.list", "domain.conf", "override.conf")
    try:
        (a.out / "ip.list").write_text("/" + a.target + "\n" + "\n".join(map(str, cidrs)) + "\n", encoding="ascii")
        (a.out / "domain.conf").write_text("", encoding="ascii")
        (a.out / "override.conf").write_text(fragment(a.staged_path, a.target, a.kind, a.override_device_policies), encoding="ascii")
    except OSError:
        for name in files:
            try: (a.out / name).unlink()
            except FileNotFoundError: pass
        try: a.out.rmdir()
        except OSError: pass
        raise
    print(f"Generated offline: {len(cidrs)} entries. No router changes.")
    return 0

if __name__ == "__main__":
    sys.exit(run())
