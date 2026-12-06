"""Tests for scripts/clean-workdirs.sh against a fake rootfs."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO / "scripts" / "clean-workdirs.sh"


def set_age_days(path: Path, days: float) -> None:
    ts = time.time() - (days * 86400)
    os.utime(path, (ts, ts))


class CleanWorkdirsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mr-clean-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

        self.home = self.tmp / "home"
        self.run_dir = self.home / "run"
        self.rootfs = self.tmp / "rootfs"
        self.home.mkdir(parents=True)
        self.run_dir.mkdir(parents=True)

        self.gh_work = self.rootfs / "root" / "actions-runner-app" / "_work"
        self.gl_builds = self.rootfs / "root" / "builds"
        self.outside_dir = self.rootfs / "root" / "important-outside"
        self.gh_work.mkdir(parents=True)
        self.gl_builds.mkdir(parents=True)
        self.outside_dir.mkdir(parents=True)

        git_usr_bin = str(Path(r"C:\Program Files\Git\usr\bin"))
        current_path = os.environ.get("PATH", "")
        path_val = f"{git_usr_bin};{current_path}" if Path(git_usr_bin).is_dir() else current_path

        self.env = {
            **os.environ,
            "PATH": path_val,
            "HOME": str(self.home),
            "MINIRUNNER_HOME": str(self.home),
            "MINIRUNNER_RUN": str(self.run_dir),
            "MINIRUNNER_ROOTFS": str(self.rootfs),
            "GH_RUNNER_ROOT": "/root",
            "GITLAB_RUNNER_WORKDIR": "/root",
        }

    def run_clean(self, *args):
        return subprocess.run(
            ["sh", str(SCRIPT), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def make_workdir(self, parent: Path, name: str, age_days: float) -> Path:
        d = parent / name
        d.mkdir(parents=True, exist_ok=True)
        f = d / "artifact.txt"
        f.write_text("payload\n")
        set_age_days(f, age_days)
        set_age_days(d, age_days)
        return d

    def test_nothing_old(self):
        recent_gh = self.make_workdir(self.gh_work, "repo-recent", age_days=2)
        recent_gl = self.make_workdir(self.gl_builds, "project-recent", age_days=1)

        dry = self.run_clean()
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("nothing older than 7 days", dry.stdout)
        self.assertTrue(recent_gh.exists())
        self.assertTrue(recent_gl.exists())

        applied = self.run_clean("--apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertTrue(recent_gh.exists())
        self.assertTrue(recent_gl.exists())

    def test_some_old_dry_run_and_apply(self):
        old_gh = self.make_workdir(self.gh_work, "repo-old", age_days=10)
        fresh_gh = self.make_workdir(self.gh_work, "repo-fresh", age_days=2)
        old_gl = self.make_workdir(self.gl_builds, "project-old", age_days=12)

        out_norm = ""
        dry = self.run_clean()
        self.assertEqual(dry.returncode, 0, dry.stderr)
        out_norm = dry.stdout.replace("\\", "/")
        self.assertIn("would remove", out_norm)
        self.assertIn(old_gh.as_posix(), out_norm)
        self.assertIn(old_gl.as_posix(), out_norm)
        self.assertNotIn(fresh_gh.as_posix(), out_norm)
        self.assertTrue(old_gh.exists())
        self.assertTrue(old_gl.exists())

        applied = self.run_clean("--apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertIn("removed", applied.stdout)
        self.assertFalse(old_gh.exists())
        self.assertFalse(old_gl.exists())
        self.assertTrue(fresh_gh.exists())

    def test_refuses_when_job_is_running(self):
        old_gh = self.make_workdir(self.gh_work, "repo-old", age_days=10)
        holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)

        lock = self.run_dir / "runner.lock"
        lock.mkdir()
        (lock / "pid").write_text(f"{holder.pid}\n")

        res = self.run_clean("--apply")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("refusing to run", res.stderr)
        self.assertTrue(old_gh.exists())

    def test_outside_paths_are_left_alone(self):
        outside_old = self.make_workdir(self.outside_dir, "keep-me", age_days=30)
        old_gh = self.make_workdir(self.gh_work, "repo-old", age_days=10)

        res = self.run_clean("--apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(old_gh.exists())
        self.assertTrue(outside_old.exists())

    def test_star_dirname_does_not_remove_fresh_dir(self):
        fresh_gh = self.make_workdir(self.gh_work, "repo-fresh", age_days=1)
        try:
            star_old = self.make_workdir(self.gh_work, "*", age_days=10)
        except OSError:
            self.skipTest("Filesystem does not allow '*' in directory names")

        res = self.run_clean("--apply")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(star_old.exists())
        self.assertTrue(fresh_gh.exists())


    def test_stops_mid_loop_when_recheck_fails(self):
        first_old = self.make_workdir(self.gh_work, "01-old-first", age_days=10)
        second_old = self.make_workdir(self.gh_work, "02-old-second", age_days=10)

        holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)

        # Create a wrapper script that invokes the real script, then creates an active
        # runner.lock right after the first recheck succeeds so a mid-loop recheck fails.
        wrapper = self.tmp / "clean_wrapper.sh"
        lock_dir = self.run_dir / "runner.lock"
        wrapper.write_text(
            "#!/bin/sh\n"
            'if [ "${1:-}" = "--_recheck" ]; then\n'
            f'  sh "{SCRIPT}" "$@"\n'
            "  rc=$?\n"
            f'  if [ "$rc" -eq 0 ] && [ ! -d "{lock_dir}" ]; then\n'
            f'    mkdir -p "{lock_dir}"\n'
            f'    printf "%s\\n" "{holder.pid}" > "{lock_dir}/pid"\n'
            "  fi\n"
            "  exit $rc\n"
            "fi\n"
            f'exec sh "{SCRIPT}" "$@"\n'
        )
        os.chmod(wrapper, 0o755)

        res = subprocess.run(
            ["sh", str(wrapper), "--apply"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("refusing to run", res.stderr)
        self.assertTrue(second_old.exists())
        self.assertTrue(first_old.exists() or second_old.exists())

    def test_stops_mid_loop_when_recheck_fails(self):
        self.make_workdir(self.gh_work, "01-old-first", age_days=10)
        second_old = self.make_workdir(self.gh_work, "02-old-second", age_days=10)

        script_copy = self.tmp / "clean-workdirs.sh"
        script_copy.write_bytes(SCRIPT.read_bytes())

        trip_file = self.tmp / "trip_recheck"
        old_block = (
            'if ! sh "$self_script" --_recheck; then\n'
            '        exit 1\n'
            '      fi'
        )
        replacement_block = (
            f'if [ -f "{trip_file.as_posix()}" ] || ! sh "$self_script" --_recheck; then\n'
            '        exit 1\n'
            '      fi\n'
            f': > "{trip_file.as_posix()}"'
        )
        updated_script = script_copy.read_text(encoding="utf-8").replace(old_block, replacement_block, 1)
        assert replacement_block in updated_script, "old_block not matched in script_copy"
        script_copy.write_text(updated_script, encoding="utf-8", newline="\n")

        res = subprocess.run(
            ["sh", str(script_copy), "--apply"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(res.returncode, 0, res.stderr)
        self.assertTrue(second_old.exists())


if __name__ == "__main__":

    unittest.main()