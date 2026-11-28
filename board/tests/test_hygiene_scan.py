"""scripts/hygiene-scan.sh catches each rule and lets the documented exceptions through.

Every sample is assembled at runtime, so this file itself stays clean under the scan.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCAN = Path(__file__).resolve().parent.parent.parent / "scripts" / "hygiene-scan.sh"
AT = "@"
DOT = "."

BAD = {
    "secret-gh": "token = " + "ghp" + "_" + "a1B2" * 9,
    "secret-gh-fine": "token = " + "github" + "_pat_" + "x" * 40,
    "secret-gl": "token = " + "glpat" + "-" + "Ab3" * 8,
    "secret-slack": "hook " + "xox" + "b-" + "1234567890-abc",
    "secret-aws": "key " + "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "secret-key": "-----" + "BEGIN OPENSSH " + "PRIVATE KEY-----",
    "email": "contact: someone" + AT + "real-company" + DOT + "io",
    "ipv4": "ListenAddress " + DOT.join(["100", "101", "7", "9"]),
    "ipv4-lan": "host " + DOT.join(["10", "0", "0", "12"]),
    "ipv4-adjacent": "hosts " + DOT.join(["127", "0", "0", "1"]) + "," + DOT.join(["10", "0", "0", "12"]),
    "path-home": "cd " + "/" + "home" + "/" + "someone/src",
    "path-mac": "open " + "/" + "Users" + "/" + "someone/src",
}
GOOD = [
    "bind " + DOT.join(["127", "0", "0", "1"]) + " and " + DOT.join(["0", "0", "0", "0"]),
    "docs " + DOT.join(["192", "0", "2", "10"]) + " " + DOT.join(["198", "51", "100", "7"]) + " "
    + DOT.join(["203", "0", "113", "254"]) + " overlay " + DOT.join(["100", "64", "0", "5"]),
    "mail user" + AT + "example" + DOT + "com, ops" + AT + "gitlab" + DOT + "example" + DOT + "org",
    "bot 12345+someone" + AT + "users" + DOT + "noreply" + DOT + "github" + DOT + "com",
    "npx @scope/some-cli" + AT + "6.24.0 install",
    "version 1.2.3, termux home /data/data/com.termux/files/home",
    "build " + DOT.join(["1", "2", "3", "4", "5"]) + " and " + DOT.join(["2026", "11", "28", "1"]),
]


@unittest.skipUnless(shutil.which("bash"), "bash not installed")
class HygieneScan(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mr-scan-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def scan(self, env=None):
        return subprocess.run(["bash", str(SCAN), str(self.tmp)], capture_output=True, text=True,
                              env={**os.environ, **(env or {})}, timeout=60)

    def test_each_rule_fails(self):
        for name, text in BAD.items():
            with self.subTest(name):
                f = self.tmp / f"{name}.txt"
                f.write_text(f"ok line\n{text}\n")
                out = self.scan()
                self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
                rule = name.split("-")[0]
                self.assertIn(f"{f}:2 [{rule}]", out.stdout)
                self.assertNotIn(text.split()[-1], out.stdout + out.stderr)  # the match is never printed
                f.unlink()

    def test_exceptions_pass(self):
        (self.tmp / "good.txt").write_text("\n".join(GOOD) + "\n")
        out = self.scan()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("clean", out.stdout)

    def test_git_dir_is_skipped(self):
        (self.tmp / ".git").mkdir()
        (self.tmp / ".git" / "x").write_text(BAD["email"])
        self.assertEqual(self.scan().returncode, 0)

    def test_denylist_from_env(self):
        (self.tmp / "notes.md").write_text("we deploy to Acme-Internal-Host tonight\n")
        deny = self.tmp.parent / f"{self.tmp.name}-deny.txt"
        self.addCleanup(lambda: deny.unlink(missing_ok=True))
        deny.write_text("\nacme-internal-host\n\n")
        out = self.scan({"HYGIENE_DENYLIST": str(deny)})
        self.assertEqual(out.returncode, 1)
        self.assertIn("notes.md:1 [deny]", out.stdout)
        self.assertNotIn("Acme-Internal-Host", out.stdout)
        deny.write_text("unrelated-term\n")
        self.assertEqual(self.scan({"HYGIENE_DENYLIST": str(deny)}).returncode, 0)

    def test_unreadable_denylist_is_an_error(self):
        out = self.scan({"HYGIENE_DENYLIST": str(self.tmp / "missing.txt")})
        self.assertEqual(out.returncode, 2)


if __name__ == "__main__":
    unittest.main()
