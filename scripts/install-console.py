#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Install only the console, CLI and their Python dependencies on v0.3."""

import argparse
import fcntl
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
HW = Path("usr/lib/python3/dist-packages/omegapi_hw.py")
OLD = "91045dcb853b9e89f2d4e3c33af1dc173d3561bcb55f8626edf960320434a663"
WEB = Path("/usr/local/sbin/omega-web")
BACKUPS = Path("/var/backups/omegapi")
LIB = Path("usr/local/lib/omegapi-web")
ALIASES = {
    "wifi": "wifisetup",
    "wifi-manager": "wifisetup",
    "wifimanager": "wifisetup",
    "oupgrade": "onion",
    "onion-console": "onion",
}
DEPS = {"python3-pampy", "python3-six", "python3-ptyprocess", "python3-tornado"}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def query(*args):
    return subprocess.check_output(args, text=True).strip()


def verify_layout(base):
    ok = {HW, HW.with_name("omega_network.py"), Path("etc/pam.d/omegapi")}
    ok.update(
        Path("usr/local/sbin") / name
        for name in ["omega-web", "onion", "wifisetup", *ALIASES]
    )
    ok.update(
        Path("usr/share/doc/omegapi") / name
        for name in [
            "COPYING.console",
            "COPYING.wifi-manager",
            "console.commit",
            "wifi-manager.commit",
        ]
    )
    files = []
    for src in (base / "files").rglob("*"):
        rel = src.relative_to(base / "files")
        if src.is_symlink():
            require(
                rel in ok
                and rel.name in ALIASES
                and os.readlink(src) == ALIASES[rel.name],
                "Unexpected symbolic link",
            )
        elif src.is_dir():
            continue
        else:
            require(
                src.is_file() and (rel in ok or LIB in rel.parents),
                "Unexpected update file",
            )
        files.append(rel)
    require(
        ok <= set(files) and (base / "files" / LIB / "server.py").is_file(),
        "Incomplete update",
    )
    return sorted(files, key=lambda r: r == HW)


def preflight():
    require(os.geteuid() == 0, "Run as root")
    require(
        query("dpkg", "--print-architecture") == "mipsel"
        and Path("/etc/debian_version").read_text().startswith("12."),
        "Requires Bookworm mipsel",
    )
    require(
        "Debian ext4 persistent root"
        in Path("/run/omega-origin").read_text().splitlines(),
        "Requires a Persistent OmegaPI root",
    )
    require(
        shutil.disk_usage("/").free > 32 << 20,
        "Free 32 MiB on the root filesystem first",
    )
    require(not query("dpkg", "--audit"), "Complete pending package operations first")
    require(
        Path("/usr/local/sbin/omega").resolve() == Path("/") / HW,
        "Unknown omega installation",
    )
    require(Path("/usr/local/sbin/omega-ssh").is_file(), "Missing v0.3 SSH setup")
    require(not Path("/etc/omegapi-first-login").exists(), "Finish first boot first")
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], check=True, cwd=BASE)
    files = verify_layout(BASE)
    for rel in files:
        dst = Path("/") / rel
        require(dst.parent.resolve() == dst.parent, "Unexpected redirected directory")
        if rel == HW:
            require(
                dst.is_file() and not dst.is_symlink() and digest(dst) == OLD,
                "Existing omega is modified or already upgraded",
            )
        else:
            require(not dst.exists() and not dst.is_symlink(), f"Would overwrite {dst}")
    packages = []
    names = set()
    for deb in sorted((BASE / "packages").glob("*.deb")):
        name = query("dpkg-deb", "-f", str(deb), "Package")
        require(name in DEPS and name not in names, "Unexpected package")
        names.add(name)
        require(
            query("dpkg-deb", "-f", str(deb), "Architecture") in ("all", "mipsel"),
            "Incorrect architecture",
        )
        status = subprocess.run(
            ["dpkg-query", "-W", "-f=" + chr(36) + "{db:Status-Status}", name],
            capture_output=True,
            text=True,
        )
        if status.returncode != 0 or status.stdout != "installed":
            packages.append(str(deb))
    require(names == DEPS, "Missing dependencies")
    return files, packages


def replace(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_symlink():
        dst.symlink_to(os.readlink(src))
        return
    fd, name = tempfile.mkstemp(dir=dst.parent, prefix=".omegapi-")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            with src.open("rb") as source:
                shutil.copyfileobj(source, f)
            os.fchmod(f.fileno(), 0o755 if src.stat().st_mode & 0o111 else 0o644)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def install(files, packages):
    os.umask(0o022)
    BACKUPS.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(
        not BACKUPS.is_symlink() and BACKUPS.stat().st_uid == 0,
        "Invalid backup directory",
    )
    saved = Path(tempfile.mkdtemp(dir=BACKUPS, prefix="before-console-"))
    old = saved / "omegapi_hw.py"
    shutil.copy2(Path("/") / HW, old)
    require(digest(old) == OLD, "Backup mismatch")
    print("Previous omega saved in", saved, flush=True)
    if packages:
        subprocess.run(["dpkg", "-i", *packages], check=True)
    require(not query("dpkg", "--audit"), "Incomplete dependencies")
    subprocess.run(
        [
            "/usr/bin/python3",
            "-I",
            "-B",
            "-c",
            "import pam,ptyprocess,tornado.web; pam.pam()",
        ],
        check=True,
    )
    restored = []
    try:
        for rel in files:
            dst = Path("/") / rel
            replace(BASE / "files" / rel, dst)
            restored.append(dst)
        for name, command in [
            ("omega", "--help"),
            ("wifisetup", "--help"),
            ("onion", "--version"),
        ]:
            subprocess.run(
                ["/usr/local/sbin/" + name, command],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        if Path("/sys/class/net/ap0").is_dir():
            subprocess.run([str(WEB), "start"], check=True, timeout=130)
            subprocess.run([str(WEB), "status"], check=True)
        else:
            print("No active AP. The console will start with the Omega access point.")
        os.sync()
    except BaseException:
        if WEB in restored:
            subprocess.run([str(WEB), "stop"], check=False)
        for target in reversed(restored):
            if target == Path("/") / HW:
                replace(old, target)
            else:
                target.unlink(missing_ok=True)
        os.sync()
        print(
            "Previous omega restored. Installed Python libraries remain available.",
            file=sys.stderr,
        )
        raise
    print("OMEGAPI-CONSOLE-INSTALLED", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check compatibility without installing"
    )
    args = parser.parse_args()
    require(os.geteuid() == 0, "Run as root")
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    os.environ["DEBIAN_FRONTEND"] = "noninteractive"
    os.umask(0o077)
    with open("/run/omegapi-console-update.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        files, packages = preflight()
        print("OMEGAPI-CONSOLE-CHECK-OK", flush=True)
        if not args.check:
            install(files, packages)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        sys.exit(f"Console update stopped: {e}")
