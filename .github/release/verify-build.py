#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Accept only a complete build from a signed tag's exact main commit."""

import json
import os
import re
import subprocess


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(repo, tag, run_id, api):
    require(repo == "ELGLabs/OmegaPI", "Unexpected repository")
    require(
        re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag) and tag != "v0.1.0",
        "Use a signed version tag from a fresh build",
    )
    require(re.fullmatch(r"[1-9][0-9]{0,18}", run_id), "Invalid run ID")
    ref = api(f"git/ref/tags/{tag}")["object"]
    require(ref["type"] == "tag", "An annotated tag is required")
    signed = api(f"git/tags/{ref['sha']}")
    target = signed["object"]["sha"]
    require(
        signed["tag"] == tag
        and signed["object"]["type"] == "commit"
        and signed["verification"]["verified"] is True
        and re.fullmatch("[0-9a-f]{40}", target),
        "Unverified release tag",
    )
    commit = api(f"commits/{target}")
    require(
        commit["sha"] == target
        and commit["commit"]["verification"]["verified"] is True,
        "Unverified release commit",
    )
    path = f"actions/runs/{run_id}"
    run = api(path)
    require(
        run["status"] == "completed"
        and run["conclusion"] == "success"
        and run["event"] == "push"
        and run["path"] == ".github/workflows/rootfs.yml"
        and run["head_branch"] == "main"
        and run["repository"]["full_name"]
        == run["head_repository"]["full_name"]
        == repo
        and run["head_sha"] == target
        and str(run["id"]) == run_id,
        "Expected a successful main push build of the exact tagged commit",
    )
    assets = api(path + "/artifacts")
    names = {"OmegaPI-cards", "OmegaPI-uboot", "OmegaPI-boot-kit", "OmegaPI-sources"}
    require(
        assets["total_count"] == len(assets["artifacts"]) == len(names)
        and {item["name"] for item in assets["artifacts"]} == names,
        "Incomplete artifact set",
    )
    for item in assets["artifacts"]:
        require(
            not item["expired"]
            and item["size_in_bytes"] > 0
            and re.fullmatch("sha256:[0-9a-f]{64}", item["digest"])
            and item["workflow_run"]["head_sha"] == target
            and str(item["workflow_run"]["id"]) == run_id,
            "Unexpected artifact revision, digest or expiration",
        )
    return target


if __name__ == "__main__":
    repo = os.environ["GITHUB_REPOSITORY"]
    tag = os.environ["RELEASE_TAG"]
    run_id = os.environ["BUILD_RUN_ID"]

    def api(path):
        return json.loads(
            subprocess.check_output(["gh", "api", f"repos/{repo}/{path}"])
        )

    sha = verify(repo, tag, run_id, api)
    print("Verified", repo, tag, sha, "from build", run_id)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"tag={tag}\ncommit={sha}\nrun_id={run_id}", file=out)
