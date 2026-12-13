import importlib.util
import ipaddress as ip
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO

here = Path(__file__).parent
spec = importlib.util.spec_from_file_location("profile", here / "make-profile.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name) / "preview"
        self.common = ["--kind","interface","--target","nwg0",
                       "--lan","192.168.10.0/24","--lan","2a01:db9:10::/64",
                       "--exclude","8.8.8.8","--exclude","2606:4700:4700::1111",
                       "--out",str(self.out)]

    def generate(self, args):
        with redirect_stdout(StringIO()):
            self.assertEqual(m.run(args), 0)

    def rejected(self, args):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
            m.run(args)
        self.assertEqual(exc.exception.code, 2)

    def test_public_and_exclusions(self):
        self.generate(self.common)
        header, *rows = (self.out / "ip.list").read_text().splitlines()
        self.assertEqual(header, "/nwg0")
        ranges = [ip.ip_network(x) for x in rows]
        contains = lambda a: any(ip.ip_address(a) in n for n in ranges)
        for a in ["1.1.1.1","8.8.8.9","2606:4700:4700::1112","2a01:db9:11::1"]:
            self.assertTrue(contains(a), a)
        for a in ["8.8.8.8","192.168.10.1","127.0.0.1","224.0.0.1","239.255.255.250",
                  "2606:4700:4700::1111","2a01:db9:10::1","fc00::1","fe80::1","ff02::1"]:
            self.assertFalse(contains(a), a)
        self.assertFalse(any(n.prefixlen == 0 for n in ranges))
        self.assertEqual((self.out / "domain.conf").read_text(), "")
        self.assertIn("GlobalRouting=false", (self.out / "override.conf").read_text())

    def test_never_overwrites(self):
        self.out.mkdir()
        (self.out / "ip.list").write_text("unchanged")
        self.rejected(self.common)
        self.assertEqual((self.out / "ip.list").read_text(), "unchanged")

    def test_no_qwdtt_full_tunnel(self):
        self.rejected(["qwdtt0" if x == "nwg0" else x for x in self.common])
        self.assertFalse(self.out.exists())

    def test_refuses_missing_ipv6_lan(self):
        self.rejected(self.common[:6] + self.common[8:])
        self.assertFalse(self.out.exists())

    def test_device_policy_override_is_opt_in(self):
        self.generate(self.common + ["--override-device-policies"])
        self.assertIn("GlobalRouting=true", (self.out / "override.conf").read_text())

if __name__ == "__main__":
    unittest.main()
