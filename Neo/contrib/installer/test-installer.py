"""Offline installer smoke using a synthetic Entware root and fixture archives."""
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest

HERE = Path(__file__).parent
SOURCE = (HERE / "install.sh").read_text()

def tar_bytes(entries):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as t:
        for name, value in entries.items():
            f = tarfile.TarInfo(name)
            f.size = len(value); f.mode = 0o755
            t.addfile(f, io.BytesIO(value))
    return data.getvalue()

def ipk(binary, label):
    return tar_bytes({"./data.tar.gz": tar_bytes({f"./opt/bin/{binary}": f"#!/bin/sh\necho {label}\n".encode()})})

class TestInstaller(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        self.opt = self.root / "opt"
        self.opt.mkdir()
        (self.opt / "bin").mkdir()
        self.tools = self.root / "tools"; self.tools.mkdir()
        self.art = self.root / "files"; self.art.mkdir()
        self.dev = self.root / "dev"; self.dev.mkdir()
        # /dev/null is readable and character-special; do not create real TUN in tests.
        (self.dev / "tun").symlink_to("/dev/null")
        self.script = self.root / "install.sh"
        self.script_data = SOURCE.replace("/opt", str(self.opt)).replace("/dev/net/tun", str(self.dev / "tun"))
        # Keep fixture paths inside the packages matching the real package paths.
        self.script_data = self.script_data.replace("." + str(self.opt) + "/bin/", "./opt/bin/")
        self.script_data = re.sub(r"export PATH=.*", f"export PATH={self.tools}:/usr/bin:/bin", self.script_data)
        self.mock(self.tools/"id", 'echo 0')
        self.mock(self.tools/"uname", 'echo "$TEST_ARCH"')
        self.mock(self.opt/"bin/opkg", 'printf "arch all 10\narch %s 200\n" "$TEST_ABI"')
        self.mock(self.tools/"curl", """while [ "$#" -gt 0 ]; do
 case "$1" in https://*) u=$1 ;; -o) shift; out=$1 ;; esac
 shift
done
cp "$FIXTURES/${u##*/}" "$out"
""")
        q = tar_bytes({
            "neo-qwdtt/hrneo-qwdtt": b"#!/bin/sh\nexit 0\n",
            "neo-qwdtt/hrneo-tun2socks": b"#!/bin/sh\necho tun2socks fixture\n",
            "neo-qwdtt/neo-x.sh": b"#!/bin/sh\necho status fixture\n",
        })
        for arch, abi in (("arm64", "aarch64-3.10"), ("mips", "mips-3.4")):
            for field, name, data in (
                ("neo_sha", f"hrneo_3.24.2-1_{abi}.ipk", ipk("hrneo", "neo fixture")),
                ("web_sha", f"hrweb_1.68.0-1_{abi}.ipk", ipk("hrweb", "web fixture")),
                ("q_sha", f"neo-qwdtt-{arch}.tar.gz", q),
            ):
                pos = self.script_data.index(f"arch={arch};")
                j = self.script_data.index(";;", pos)
                segment = self.script_data[pos:j]
                segment = re.sub(field+r"=[a-f0-9]{64}", field+"="+hashlib.sha256(data).hexdigest(),segment)
                self.script_data = self.script_data[:pos]+segment+self.script_data[j:]
                (self.art/name).write_bytes(data)
        self.script.write_text(self.script_data)
        self.dest = self.opt / "neo-x/preview-2"

    def mock(self, path, body):
        path.write_text("#!/bin/sh\n"+body+"\n"); path.chmod(0o755)

    def invoke(self, cpu="aarch64", abi="aarch64-3.10"):
        return subprocess.run(["sh",str(self.script)], text=True, capture_output=True,
             env=dict(os.environ,TEST_ARCH=cpu,TEST_ABI=abi,FIXTURES=str(self.art)))

    def test_arm_install_and_keeps_existing(self):
        r=self.invoke()
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertEqual((self.dest/"hrneo.conf").read_text(),"autoStart=false\n")
        real=self.dest/"qwdtt/profile.json"; real.write_text("unchanged")
        r=self.invoke()
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn("Already installed",r.stdout)
        self.assertEqual(real.read_text(),"unchanged")

    def test_mips_install(self):
        r=self.invoke("mips","mips-3.4")
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertEqual((self.dest/".neo-x-preview-2").read_text(),"mips\n")

    def test_invalid_abi_no_install(self):
        r=self.invoke("mips","mipsel-3.4")
        self.assertNotEqual(r.returncode,0)
        self.assertFalse(self.dest.exists())

    def test_bad_digest_no_install(self):
        (self.art/"neo-qwdtt-arm64.tar.gz").write_bytes(b"corrupt")
        r=self.invoke()
        self.assertNotEqual(r.returncode,0)
        self.assertFalse(self.dest.exists())
        self.assertFalse((self.opt/"neo-x/.install-lock").exists())

    def test_unmanaged_destination_not_overwritten(self):
        self.dest.mkdir(parents=True)
        other=self.dest/"owner-file"; other.write_text("mine")
        r=self.invoke()
        self.assertNotEqual(r.returncode,0)
        self.assertEqual(other.read_text(),"mine")

if __name__=="__main__":
    unittest.main()
