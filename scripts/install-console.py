#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Install the console and CLI on a supported stock OmegaPI Persistent card."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
HW = Path("usr/lib/python3/dist-packages/omegapi_hw.py")
SSH = Path("usr/local/sbin/omega-ssh")
STOCK_SSH = "354d771f35fae73760dba9d66713cd0d562423c440422d4ecc5fb1726037fdf1"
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
EXPANSIONS = {
    name: "omega-expansion"
    for name in (
        "relay-exp",
        "pwm-exp",
        "oled-exp",
        "adc-exp",
        "power-dock2",
        "qwiic-exp",
    )
}
NEW_ALIASES = {
    **EXPANSIONS,
    "uci": "omega-compat",
    "ubus": "omega-compat",
    "console-install-tool": "omega-compat",
}
ALIASES.update(NEW_ALIASES)
DOCK_ALIASES = {"expled": "omega", "power-dock": "omega"}
ALIASES.update(DOCK_ALIASES)
UTILITY_ALIASES = {
    name: "omega-compat" for name in ("block", "urlencode", "urldecode", "iwinfo")
}
UTILITY_ALIASES["gpioIrq"] = "omega"
ALIASES.update(UTILITY_ALIASES)
# Shipped as part of the base OS since v0.2. Only replace stock files.
STOCK_MODULES = {
    HW.parent
    / "onionGpio.py": "cb76f20f96352cd2f3e7228ae2e9ad7de7d20d06fe71050015e203cad74b221b",
    HW.parent
    / "OmegaExpansion/onionI2C.py": "dc04a813c37f136933b75c08a24638c9d20b326fdcfdd24c63454218c67259fc",
    HW.parent
    / "OmegaExpansion/onionSpi.py": "2c1d2efdca4a60b43c9e411c6cb708663beab855d693b9928b7cd47b65a47efa",
}
DEPS = {"python3-pampy", "python3-six", "python3-ptyprocess", "python3-tornado"}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def digest(p):
    hasher = hashlib.sha256()
    with p.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def query(*args):
    return subprocess.check_output(args, text=True).strip()


def verify_layout(base):
    ok = {
        HW,
        *STOCK_MODULES,
        HW.with_name("omega_docks.py"),
        HW.with_name("omega_network.py"),
        Path("etc/pam.d/omegapi"),
    }
    ok.update(
        Path("usr/local/sbin") / name
        for name in [
            "omega-web",
            "omega-ssh",
            "onion",
            "wifisetup",
            "omega-expansion",
            "omega-camera",
            "omega-softpwm",
            "omega-serial",
            "omega-compat",
            *ALIASES,
        ]
    )
    ok.update(
        Path("usr/share/doc/omegapi") / name
        for name in [
            "COPYING.console",
            "COPYING.expansion",
            "COPYING.wifi-manager",
            "console.commit",
            "wifi-manager.commit",
        ]
    )
    ok.update(
        Path("usr/lib") / f"libonion{name}.so"
        for name in ("i2c", "debug", "mcp23008", "relayexp", "pwmexp", "oledexp")
    )
    ok.update(
        Path("usr/include") / f"{name}.h"
        for name in (
            "onion-i2c",
            "onion-debug",
            "onion-mcp23008-driver",
            "relay-exp",
            "pwm-exp",
            "oled-exp",
        )
    )
    ok.update(
        HW.parent / "OmegaExpansion" / f"{name}.py"
        for name in ("_exp", "AdcExp", "Qwiic", "relayExp", "pwmExp", "oledExp")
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


def private_path(path, *, directory=False):
    require(
        path.resolve() == path
        and (path.is_dir() if directory else path.is_file())
        and path.stat().st_uid == os.geteuid()
        and not path.stat().st_mode & 0o022,
        "Invalid backup directory or record",
    )


def checked_backup(reference):
    require(
        isinstance(reference, str)
        and re.fullmatch(r"before-console-[a-z0-9_]{8} [a-f0-9]{64}", reference),
        "Invalid backup name",
    )
    name, expected = reference.split()
    saved = BACKUPS / name
    private_path(saved, directory=True)
    record = saved / "receipt.json"
    private_path(record)
    require(
        record.stat().st_size <= 256 * 1024 and digest(record) == expected,
        "Backup record checksum mismatch",
    )
    return saved


def reference(saved):
    return saved.name + " " + digest(saved / "receipt.json")


def active_backup():
    path = BACKUPS / "current"
    if not path.exists() and not path.is_symlink():
        return None
    private_path(BACKUPS, directory=True)
    private_path(path)
    require(path.stat().st_size < 128, "Invalid backup record")
    return checked_backup(path.read_text().strip())


def select_backup(saved):
    path = BACKUPS / "current"
    if saved is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile("w", dir=BACKUPS, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(reference(saved) + "\n")
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def record_update(saved, changes, known, base=BASE):
    """Remember only the shipped application. Never copy account or Wi-Fi data."""
    previous = active_backup()
    payload = base / "files"
    installed = {}
    for src in payload.rglob("*"):
        if src.is_symlink():
            value = "link:" + os.readlink(src)
        elif src.is_file():
            value = digest(src)
        else:
            continue
        installed[str(src.relative_to(payload))] = value
    record = {
        "bundle": digest(base / "SHA256SUMS"),
        "previous": reference(previous) if previous else None,
        "installed": installed,
        "before": {str(rel): known.get(rel) for rel in changes},
    }
    with (saved / "receipt.json").open("x") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(record, f)
        f.flush()
        os.fsync(f.fileno())


def receipt(saved, files):
    path = saved / "receipt.json"
    private_path(path)
    require(path.stat().st_size <= 256 * 1024, "Invalid backup record size")
    record = json.loads(path.read_text())
    require(
        isinstance(record, dict)
        and set(record) == {"bundle", "previous", "installed", "before"}
        and isinstance(record["before"], dict)
        and isinstance(record["installed"], dict)
        and str(HW) in record["installed"]
        and record["before"].keys() <= record["installed"].keys()
        and record["installed"].keys() <= {str(p) for p in files},
        "Backup does not match this application layout",
    )
    return record


def recorded_changes(files, saved, root, base):
    """Support a follow-up build only when every previously installed file matches."""
    installed = receipt(saved, files)["installed"]
    changes, known = [], {}
    for rel in files:
        src, dst = base / "files" / rel, root / rel
        require(dst.parent.resolve() == dst.parent, "Unexpected redirected directory")
        if str(rel) not in installed:
            require(not dst.exists() and not dst.is_symlink(), f"Would overwrite {dst}")
            changes.append(rel)
            continue
        expected = installed[str(rel)]
        if src.is_symlink():
            require(
                dst.is_symlink()
                and os.readlink(src) == os.readlink(dst)
                and expected == "link:" + os.readlink(src),
                f"Unexpected command link: {dst}",
            )
            continue
        require(
            not dst.is_symlink() and dst.is_file() and digest(dst) == expected,
            f"Missing or modified file: {dst}",
        )
        known[rel] = expected
        if digest(src) != expected:
            changes.append(rel)
    return changes, known


def existing_install(files, root=Path("/"), base=BASE):
    """Match the entire previous payload, including the command aliases."""
    saved = active_backup()
    if saved:
        return recorded_changes(files, saved, root, base)
    old = root / HW
    require(old.is_file() and not old.is_symlink(), "Unknown omega installation")
    old_hw = digest(old)
    fresh = old_hw == OLD
    known = {HW: OLD}
    new_links = set(DOCK_ALIASES) | set(NEW_ALIASES)
    if not fresh:
        known = {}
        current = base / "files"
        if digest(current / HW) == old_hw:
            # An exact re-run must also work before this development build
            # has a published manifest. Check every file and command link.
            exact = True
            matched = {}
            for rel in files:
                src, dst = current / rel, root / rel
                require(
                    dst.parent.resolve() == dst.parent,
                    "Unexpected redirected directory",
                )
                if src.is_symlink():
                    if not dst.is_symlink() or os.readlink(dst) != os.readlink(src):
                        exact = False
                        break
                elif (
                    dst.is_symlink() or not dst.is_file() or digest(dst) != digest(src)
                ):
                    exact = False
                    break
                else:
                    matched[rel] = digest(src)
            if exact:
                return [], matched
        for manifest in sorted(base.glob("console-0.[456].*.sha256")):
            candidate = {}
            for line in manifest.read_text().splitlines():
                sha, name = line.split("  ", 1)
                candidate[Path(name)] = sha
            if candidate.get(HW) == old_hw:
                if manifest.name.startswith("console-0.6."):
                    new_links = set()
                elif manifest.name.startswith("console-0.5."):
                    new_links = set(DOCK_ALIASES)
                known = candidate
                break
        require(known, "Unknown or modified omega version")
        # Legacy icons that are no longer served are left alone on existing cards.
        retired = {
            rel
            for rel in known
            if rel.parent == LIB / "public" and rel.suffix == ".png"
        }
        require(
            known.keys() - retired <= set(files), "Missing files from previous release"
        )
    # v0.6.0 first bundled the Dock-aware versions of these base modules.
    # Never replace a version-specific hash with the older base image hash.
    for path, sha in STOCK_MODULES.items():
        if path in files:
            known.setdefault(path, sha)
    if SSH in files:
        # This helper shipped in the base image before the console existed.
        known.setdefault(SSH, STOCK_SSH)
    changes = []
    for rel in files:
        src = base / "files" / rel
        dst = root / rel
        require(dst.parent.resolve() == dst.parent, "Unexpected redirected directory")
        if rel in known:
            require(
                dst.is_file() and not dst.is_symlink() and digest(dst) == known[rel],
                f"Missing or modified file: {dst}",
            )
            if digest(src) == known[rel]:
                continue
        elif (
            not fresh
            and src.is_symlink()
            and rel.name not in new_links
            and rel.name not in UTILITY_ALIASES
        ):
            require(
                dst.is_symlink() and os.readlink(dst) == os.readlink(src),
                f"Unexpected command link: {dst}",
            )
            continue
        else:
            require(not dst.exists() and not dst.is_symlink(), f"Would overwrite {dst}")
        changes.append(rel)
    return changes, known


def preflight(rollback=False):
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
    require(Path("/usr/local/sbin/omega-ssh").is_file(), "Missing OmegaPI SSH setup")
    require(not Path("/etc/omegapi-first-login").exists(), "Finish first boot first")
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], check=True, cwd=BASE)
    payload = verify_layout(BASE)
    if rollback:
        return rollback_plan(payload)
    files, known = existing_install(payload)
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
            check=False,
            capture_output=True,
            text=True,
        )
        if status.returncode != 0 or status.stdout != "installed":
            packages.append(str(deb))
    require(names == DEPS, "Missing dependencies")
    return files, packages, known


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


def backup(files, known, root=Path("/")):
    os.umask(0o022)
    BACKUPS.mkdir(parents=True, mode=0o700, exist_ok=True)
    private_path(BACKUPS, directory=True)
    saved = Path(tempfile.mkdtemp(dir=BACKUPS, prefix="before-console-"))
    for rel in files:
        if rel in known:
            dst = saved / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, dst)
            require(digest(dst) == known[rel], f"Backup mismatch: {rel}")
    os.sync()
    return saved


def restore(restored, saved, root=Path("/")):
    for rel in reversed(restored):
        if (saved / rel).is_file():
            replace(saved / rel, root / rel)
        else:
            (root / rel).unlink(missing_ok=True)


def rollback_plan(files, root=Path("/"), base=BASE):
    saved = active_backup()
    require(saved, "No previous console update to restore")
    record = receipt(saved, files)
    require(
        record["bundle"] == digest(base / "SHA256SUMS")
        and record["installed"].keys() == {str(rel) for rel in files},
        "Use the installer from the most recent console update",
    )
    changes, _ = recorded_changes(files, saved, root, base)
    require(not changes, "Console files differ from the current bundle")
    previous = None
    if record["previous"] is not None:
        previous = checked_backup(record["previous"])
        require(previous != saved, "Invalid previous update")
    before = record["before"]
    prior = dict(record["installed"])
    for name, expected in before.items():
        path = saved / name
        if expected is None:
            require(
                not path.exists() and not path.is_symlink(), "Unexpected backup file"
            )
            del prior[name]
        else:
            private_path(path)
            require(digest(path) == expected, f"Backup mismatch: {name}")
            prior[name] = expected
    if previous:
        require(
            prior == receipt(previous, files)["installed"],
            "Previous update does not match the backup",
        )
    return [rel for rel in files if str(rel) in before], saved, previous


def web_running():
    return (
        WEB.exists()
        and subprocess.run(
            [str(WEB), "status"], check=False, stdout=subprocess.DEVNULL
        ).returncode
        == 0
    )


def start_web():
    subprocess.run([str(WEB), "start"], check=True, timeout=130)
    subprocess.run([str(WEB), "status"], check=True)


def rollback(files, saved, previous, root=Path("/"), base=BASE):
    """Revert only the latest application change, including newly added aliases."""
    was_running = web_running()
    if was_running:
        subprocess.run([str(WEB), "stop"], check=True)
    restored = []
    try:
        for rel in files:
            dst = root / rel
            src = saved / rel
            if src.is_file():
                replace(src, dst)
                restored.append(rel)
                require(digest(dst) == digest(src), f"Restore mismatch: {dst}")
            else:
                dst.unlink()
                restored.append(rel)
        if was_running and WEB.exists():
            start_web()
        os.sync()
        select_backup(previous)
        os.sync()
    except BaseException:
        if was_running and WEB.exists():
            subprocess.run([str(WEB), "stop"], check=False)
        for rel in reversed(restored):
            replace(base / "files" / rel, root / rel)
        select_backup(saved)
        os.sync()
        if was_running:
            start_web()
        raise
    print("Previous application restored. Debian packages were kept.")
    print("OMEGAPI-CONSOLE-RESTORED", flush=True)


def install(files, packages, known):
    if not files and not packages:
        print("Console is already up to date. No services were restarted.")
        print("OMEGAPI-CONSOLE-INSTALLED", flush=True)
        return
    previous = active_backup()
    saved = backup(files, known)
    record_update(saved, files, known)
    os.sync()
    print("Previous application files saved in", saved, flush=True)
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
    was_running = web_running()
    if was_running:
        subprocess.run([str(WEB), "stop"], check=True)
    try:
        for rel in files:
            dst = Path("/") / rel
            src = BASE / "files" / rel
            replace(src, dst)
            restored.append(rel)
            if not src.is_symlink():
                require(digest(dst) == digest(src), f"Install mismatch: {dst}")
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
            start_web()
        else:
            print("No active AP. The console will start with the Omega access point.")
        os.sync()
        select_backup(saved)
        os.sync()
    except BaseException:
        if WEB.exists():
            subprocess.run([str(WEB), "stop"], check=False)
        restore(restored, saved)
        select_backup(previous)
        os.sync()
        if was_running:
            subprocess.run([str(WEB), "start"], check=True, timeout=130)
        print(
            "Previous application files restored. Installed Python libraries remain available.",
            file=sys.stderr,
        )
        raise
    print("OMEGAPI-CONSOLE-INSTALLED", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check compatibility without installing"
    )
    parser.add_argument(
        "--rollback",
        action="store_true",
        help="Restore the previous application using the latest update bundle",
    )
    args = parser.parse_args()
    require(os.geteuid() == 0, "Run as root")
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    os.environ["DEBIAN_FRONTEND"] = "noninteractive"
    os.umask(0o077)
    with open("/run/omegapi-console-update.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = preflight(rollback=args.rollback)
        if args.rollback:
            print(f"Restore {len(plan[0])} application entries from {plan[1]}.")
        else:
            print(
                f"Update {len(plan[0])} application entries and install {len(plan[1])} packages."
            )
        print("OMEGAPI-CONSOLE-CHECK-OK", flush=True)
        if not args.check:
            if args.rollback:
                rollback(*plan)
            else:
                install(*plan)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
        sys.exit(f"Console update stopped: {e}")
