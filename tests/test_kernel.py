"""Check that moving the kernel branch cannot change an existing build."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/fetch-kernel.sh"


class KernelPinTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "scripts").mkdir()
        self.dest = self.root / "build/run"
        self.dest.mkdir(parents=True)
        self.script = self.root / "scripts" / SCRIPT.name
        shutil.copyfile(SCRIPT, self.script)
        self.pin = self.root / "scripts/linux.commit"
        self.env = dict(os.environ, GIT_ALLOW_PROTOCOL="file",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.repo = self.root / "build/linux.git"

    def fetch(self, success=True):
        run = subprocess.run(
            ["bash", self.script, self.dest], env=self.env, capture_output=True, text=True
        )
        self.assertEqual(run.returncode == 0, success, run.stderr)
        return run

    def test_branch_or_short_hash_is_not_a_pin(self):
        for ref in ["OmegaPI", "v7.4", "0123456", "x" * 40, "0" * 40 + "\nmain"]:
            with self.subTest(ref=ref):
                self.pin.write_text(ref + "\n")
                self.assertIn("full kernel commit ID", self.fetch(False).stderr)
                self.assertFalse(self.repo.exists())

    def test_moving_branch_does_not_change_export(self):
        def git(*args):
            return subprocess.check_output(
                ["git", *args], cwd=self.repo, env=self.env, text=True
            ).strip()

        self.repo.mkdir()
        git("init", "-q", "-b", "OmegaPI")
        configs = self.repo / "arch/mips/configs"
        configs.mkdir(parents=True)
        (configs / "omegapi_defconfig").write_text("board\n")
        (configs / "omegapi_malta_defconfig").write_text("guest\n")

        def revision(text):
            (self.repo / "README").write_text(text)
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "fixture")
            return git("rev-parse", "HEAD")

        pinned = revision("pinned")
        self.pin.write_text(pinned + "\n")
        self.assertNotEqual(revision("newer"), pinned)
        # Mirror only the test objects into a disposable bare Git cache.
        temp_repo = self.root / "fixture"
        self.repo.rename(temp_repo)
        subprocess.run(["git", "clone", "--bare", "-q", temp_repo, self.repo],
                       env=self.env, check=True)
        self.fetch()
        archive = self.dest / "linux-omegapi.tar.gz"
        self.assertEqual((self.dest / "KERNEL_REVISION").read_text(), pinned + "\n")
        expected = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual((self.dest / (archive.name + ".sha256")).read_text(),
                         f"{expected}  {archive.name}\n")
        with tarfile.open(archive, "r:gz") as data:
            self.assertEqual(data.pax_headers["comment"], pinned)
            self.assertEqual(data.extractfile("linux-omegapi/README").read(), b"pinned")
        self.fetch(False)
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), expected)
