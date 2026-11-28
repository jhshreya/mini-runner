"""Control scripts: one copy at a time (pidfile + lock) and stop kills the whole process group.

The real programs (python3 server.py, proot-distro) are replaced by small shell fakes that keep the same
command line markers the scripts look for ("server.py", "proot") and spawn a child that ignores SIGTERM,
so only a process-group KILL can take it down.
"""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
FAKE = """#!/bin/sh
sh -c 'trap "" TERM; sleep 300' &
echo $! >> "$MINIRUNNER_RUN/children"
wait
"""


def alive(pid):
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


def procs_with(marker, tag):
    """pids whose command line holds both the marker and this test's temp dir."""
    out = []
    for d in Path("/proc").glob("[0-9]*"):
        try:
            cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if marker in cmd and tag in cmd and alive(int(d.name)):
            out.append(int(d.name))
    return out


@unittest.skipUnless(Path("/proc/self/cmdline").exists() and shutil.which("setsid"), "needs Linux /proc and setsid")
class CtlBase(unittest.TestCase):
    script = None
    marker = None

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mr-ctl-"))
        self.run_dir = self.tmp / "run"
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for name in ("fake-python", "proot-distro"):
            (bin_dir / name).write_text(FAKE)
            (bin_dir / name).chmod(0o755)
        self.env = {**os.environ, "HOME": str(self.tmp), "MINIRUNNER_HOME": str(self.tmp),
                    "MINIRUNNER_RUN": str(self.run_dir), "MINIRUNNER_PYTHON": str(bin_dir / "fake-python"),
                    "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}", "GH_RUNNER_IDS": "app api"}
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.ctl("stop")
        for pid in procs_with(str(self.tmp), str(self.tmp)) + self.children():
            try:
                os.kill(pid, 9)
            except OSError:
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ctl(self, *args):
        return subprocess.run(["sh", str(REPO / self.script), *args], env=self.env, capture_output=True,
                              text=True, timeout=60)

    def children(self):
        f = self.run_dir / "children"
        return [int(x) for x in f.read_text().split()] if f.exists() else []

    def wait_for(self, cond, secs=5):
        end = time.time() + secs
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.05)
        return cond()


class BoardCtl(CtlBase):
    script = "board/board-ctl.sh"
    marker = "server.py"
    copies = 1

    def test_start_twice_runs_one_copy(self):
        self.assertEqual(self.ctl("start").returncode, 0)
        out = self.ctl("start")
        self.assertIn("already running", out.stdout)
        self.assertTrue(self.wait_for(lambda: len(self.children()) == self.copies))
        self.assertEqual(len(procs_with(self.marker, str(self.tmp))), self.copies)

    def test_concurrent_starts_run_one_copy(self):
        ps = [subprocess.Popen(["sh", str(REPO / self.script), "start"], env=self.env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(3)]
        for p in ps:
            p.wait(60)
        self.assertTrue(self.wait_for(lambda: len(self.children()) >= self.copies))
        time.sleep(0.3)
        self.assertEqual(len(procs_with(self.marker, str(self.tmp))), self.copies)
        self.assertEqual(len(self.children()), self.copies)

    def test_stop_kills_the_process_group(self):
        self.ctl("start")
        self.assertTrue(self.wait_for(lambda: len(self.children()) == self.copies))
        kids = self.children()
        self.assertTrue(all(alive(k) for k in kids))
        self.assertEqual(self.ctl("stop").returncode, 0)
        self.assertTrue(self.wait_for(lambda: not any(alive(k) for k in kids)), "a child survived stop")
        self.assertEqual(procs_with(self.marker, str(self.tmp)), [])
        self.assertFalse(list(self.run_dir.glob("*.lock")), "lock left behind")

    def test_stale_pidfile_does_not_block_start(self):
        self.run_dir.mkdir(parents=True, exist_ok=True)
        for name in ("board.pid", "runner.pid", "gh-app.pid", "gh-api.pid"):
            (self.run_dir / name).write_text(str(os.getpid()))  # alive, but not our process
        out = self.ctl("start")
        self.assertNotIn("already running", out.stdout)
        self.assertTrue(self.wait_for(lambda: len(self.children()) == self.copies))


class RunnerCtl(BoardCtl):
    script = "scripts/runner-ctl.sh"
    marker = "proot"
    copies = 1


class GhRunnersCtl(BoardCtl):
    script = "scripts/gh-runners-ctl.sh"
    marker = "proot"
    copies = 2

    def test_empty_ids_is_a_no_op(self):
        self.env["GH_RUNNER_IDS"] = ""
        out = self.ctl("start")
        self.assertEqual(out.returncode, 0)
        self.assertIn("nothing to do", out.stdout)


del CtlBase

if __name__ == "__main__":
    unittest.main()
