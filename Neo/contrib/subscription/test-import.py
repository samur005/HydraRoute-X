import base64
import importlib.util
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

here = Path(__file__).parent
spec = importlib.util.spec_from_file_location("feed", here / "import.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

Q = "qwdtt://config?peer=vpn.example.test%3A443&hashes=fixture&pass=private-fixture&workers=5&obfs=video&turntcp=1"
LINKS = ("vless", "naive+https", "anytls", "mierus", "olcrtc", "ss", "http2", "vpn", "hy2")

class ImportTest(unittest.TestCase):
    def test_base64_and_plain(self):
        raw = ("\n".join(f"{p}://fixture" for p in LINKS) + "\n" + Q).encode()
        self.assertEqual(m.parse_body(raw), m.parse_body(base64.b64encode(raw).rstrip(b"=")))
        kind, counts, q = m.parse_body(raw)
        self.assertEqual(kind, "link profiles")
        self.assertEqual(len(counts), 10)
        self.assertEqual(q, [Q])

    def test_xray_counts_known_outbounds(self):
        raw = b'[{"outbounds":[{"protocol":"vless"},{"protocol":"freedom"},{"protocol":"hysteria"}]}]'
        self.assertEqual(m.parse_body(raw), ("Xray JSON outbounds", {"VLESS":1,"Hysteria":1}, []))

    def test_export_is_private_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "profile.json"
            args = [sys.executable,str(here/"import.py"),"--qwdtt-index","1","--out",str(output)]
            p = subprocess.run(args,input=Q.encode(),capture_output=True,check=True)
            self.assertNotIn(b"private-fixture", p.stdout+p.stderr)
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            cfg = json.loads(output.read_text())
            self.assertEqual(cfg["workers"], 5)
            self.assertEqual(cfg["obfs"], "video")
            self.assertTrue(cfg["turn_tcp"])
            self.assertFalse(cfg["no_tls"])
            p = subprocess.run(args,input=Q.encode(),capture_output=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(json.loads(output.read_text()), cfg)

    def test_anytls_stays_strict(self):
        cfg,warn = m.singbox_profile("anytls://fixture@vpn.example.test:443/?sni=host.example.test&insecure=1")
        self.assertTrue(warn)
        self.assertNotIn("insecure", cfg["outbounds"][0]["tls"])
        self.assertEqual(cfg["inbounds"][0]["listen"], "127.0.0.1")
        self.assertEqual(cfg["route"]["final"], "selected")

    def test_shadowsocks_and_plugin_guard(self):
        cred = base64.urlsafe_b64encode(b"aes-128-gcm:test-only").decode().rstrip("=")
        raw = f"ss://{cred}@vpn.example.test:443"
        cfg,warn = m.singbox_profile(raw)
        self.assertFalse(warn)
        self.assertEqual(cfg["outbounds"][0]["method"], "aes-128-gcm")
        with self.assertRaises(ValueError):
            m.singbox_profile(raw+"?plugin=unknown")

    def test_invalid_duplicate_and_newline_fail(self):
        for bad in (Q+"&pass=second",Q.replace("private-fixture","one%0Atwo")):
            with self.assertRaises(ValueError):
                m.parse_qwdtt(bad)

if __name__ == "__main__":
    unittest.main()
