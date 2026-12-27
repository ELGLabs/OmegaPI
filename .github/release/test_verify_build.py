# SPDX-License-Identifier: GPL-2.0-only
"""Offline fixture for the optional manual release path."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

spec = spec_from_file_location(
    "verify_build", Path(__file__).with_name("verify-build.py")
)
verifier = module_from_spec(spec)
spec.loader.exec_module(verifier)
REPO = "ELGLabs/OmegaPI"
COMMIT = "a" * 40
TAG = "v0.6.0"
RUN = "actions/runs/71"


def fixture():
    return {
        "git/ref/tags/" + TAG: {"object": {"type": "tag", "sha": "b" * 40}},
        "git/tags/" + "b" * 40: {
            "tag": TAG,
            "object": {"type": "commit", "sha": COMMIT},
            "verification": {"verified": True},
        },
        "commits/" + COMMIT: {
            "sha": COMMIT,
            "commit": {"verification": {"verified": True}},
        },
        RUN: {
            "id": 71,
            "status": "completed",
            "conclusion": "success",
            "event": "push",
            "path": ".github/workflows/rootfs.yml",
            "head_branch": "main",
            "repository": {"full_name": REPO},
            "head_repository": {"full_name": REPO},
            "head_sha": COMMIT,
        },
        RUN + "/artifacts": {
            "total_count": 4,
            "artifacts": [
                {
                    "name": "OmegaPI-" + name,
                    "expired": False,
                    "size_in_bytes": 128,
                    "digest": "sha256:" + "c" * 64,
                    "workflow_run": {"id": 71, "head_sha": COMMIT},
                }
                for name in ("cards", "uboot", "boot-kit", "sources")
            ],
        },
    }


class ReleaseBuild(unittest.TestCase):
    def test_matching_tag(self):
        self.assertEqual(
            verifier.verify(REPO, TAG, "71", fixture().__getitem__), COMMIT
        )

    def test_refuse_invalid_dispatch(self):
        for tag, run in (("main", "71"), ("v0.1.0", "71"), (TAG, ""), (TAG, "X")):
            with self.assertRaises(ValueError):
                verifier.verify(REPO, tag, run, self.fail)

    def test_refuse_wrong_run(self):
        for key, value in (
            ("status", "queued"),
            ("conclusion", "failure"),
            ("head_sha", "d" * 40),
            ("event", "pull_request"),
            ("head_branch", "topic"),
            ("path", "different.yml"),
            ("head_repository", {"full_name": "fork/OmegaPI"}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                data = fixture()
                data[RUN][key] = value
                verifier.verify(REPO, TAG, "71", data.__getitem__)

    def test_refuse_wrong_assets(self):
        for key, value in (
            ("expired", True),
            ("digest", "absent"),
            ("name", "OmegaPI-sources"),
            ("workflow_run", {"id": 72, "head_sha": COMMIT}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                data = fixture()
                data[RUN + "/artifacts"]["artifacts"][0][key] = value
                verifier.verify(REPO, TAG, "71", data.__getitem__)

    def test_refuse_unsigned(self):
        for target in ("tag", "commit"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                data = fixture()
                item = (
                    data["git/tags/" + "b" * 40]
                    if target == "tag"
                    else data["commits/" + COMMIT]["commit"]
                )
                item["verification"]["verified"] = False
                verifier.verify(REPO, TAG, "71", data.__getitem__)


if __name__ == "__main__":
    unittest.main()
