#!/usr/bin/env python3
"""Install a curated copy using each host's own plugin manager (Python 3.9+)."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

SRC = Path(__file__).resolve().parent
BASE = Path.home() / ".local/share/x-personal-ops"
VENV = BASE / "venv"
PY = VENV / "bin/python"
DEST = BASE / "plugin"
NAME = "x-personal-ops"
MARKET = "x-personal-ops-local"
SELECTOR = NAME + "@" + MARKET
SKILL = Path("skills/x-daily-report")
HOSTS = {"claude": "claude", "codex": "codex", "deepseek": "dsh"}
# Never let a marketplace copy a checkout's private files, virtualenv or Git history.
FILES = [
    "LICENSE", ".claude-plugin/icon.png", "package.json",
    "cordis.patch.yml", "deepseek.mjs", ".agents/plugins/marketplace.json",
    ".codex-plugin/plugin.json", ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
] + [SKILL / name for name in (
    "SKILL.md", "requirements.txt", "assets/zh.json", "agents/openai.yaml",
    "scripts/report.py", "scripts/style.py", "scripts/history.py", "scripts/overview.py",
)]


def run(*cmd, capture=False):
    p = subprocess.run(cmd, check=True, text=True, stdout=subprocess.PIPE if capture else None)
    return p.stdout


def read_json(*cmd):
    return json.loads(run(*cmd, capture=True))


def deploy():
    if BASE.is_symlink() or DEST.is_symlink() or VENV.is_symlink():
        raise ValueError(f"Refusing a symlink in the install path at {BASE}")
    BASE.mkdir(parents=True, exist_ok=True, mode=0o700)
    marker = BASE / ".managed"
    if (DEST.exists() or VENV.exists()) and not marker.is_file():
        raise ValueError(f"Existing directory is not managed by this installer. Left unchanged at {BASE}")
    marker.touch()
    if not PY.exists():
        run(sys.executable, "-m", "venv", VENV)
    run(PY, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:",
        "-r", SRC / SKILL / "requirements.txt")
    with tempfile.TemporaryDirectory(dir=BASE) as work:
        new = Path(work) / "plugin"
        for item in FILES:
            target = new / item
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SRC / item, target)
        run(PY, "-B", new / SKILL / "scripts/report.py", "--help", capture=True)
        old = Path(work) / "previous"
        if DEST.exists():
            DEST.rename(old)
        try:
            new.rename(DEST)
        except OSError:
            if old.exists():
                old.rename(DEST)
            raise
    print("Plugin directory", DEST, flush=True)


def marketplace(host, remove):
    claude = host == "claude"
    cli = (host, "plugin")
    catalogs = read_json(*cli, "marketplace", "list", "--json")
    if not claude:
        catalogs = catalogs["marketplaces"]
    current = next((r for r in catalogs if r["name"] == MARKET), None)
    if current:
        path = current.get("installLocation" if claude else "root")
        if not path or Path(path).resolve() != DEST.resolve():
            raise ValueError(f"{host} has already registered {MARKET} from another source")
    elif remove:
        return
    else:
        run(*cli, "marketplace", "add", DEST)
    if remove:
        if claude:
            if any(p["id"] == SELECTOR and p.get("scope") == "user"
                   for p in read_json(*cli, "list", "--json")):
                run(*cli, "uninstall", SELECTOR, "--keep-data")
            run(*cli, "marketplace", "remove", MARKET, "--scope", "user")
        else:
            if installed_codex():
                run(*cli, "remove", SELECTOR)
            run(*cli, "marketplace", "remove", MARKET)
        return
    if claude:
        run(*cli, "install", SELECTOR)
        info = run(*cli, "details", SELECTOR, capture=True)
        if "x-daily-report" not in info or not any(
            p["id"] == SELECTOR and p.get("enabled") for p in read_json(*cli, "list", "--json")
        ):
            raise ValueError("Claude Code did not enable the plugin. Check the plugin list")
    else:
        result = read_json(*cli, "add", SELECTOR, "--json")
        path = Path(result["installedPath"])
        if not (path / SKILL / "SKILL.md").is_file() or not any(
            item["enabled"] for item in installed_codex()
        ):
            raise ValueError("Codex did not enable the plugin. Check the plugin list")


def installed_codex():
    listing = read_json("codex", "plugin", "list", "--marketplace", MARKET, "--json")
    return [item for item in listing["installed"] if item["pluginId"] == SELECTOR]


def deepseek(profile, remove):
    home = Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh")
    config = home / "profiles" / profile / "package.json"
    source = "link:" + str(DEST)
    existing = None
    if config.is_file():
        state = json.loads(config.read_text(encoding="utf-8"))
        existing = state.get("dependencies", {}).get(NAME)
    if existing and existing != source:
        raise ValueError(f"DeepSeek already uses a different source for this plugin at {existing}")
    if remove and not existing:
        return
    run("dsh", "plugin", "--profile", profile, "remove" if remove else "add",
        NAME if remove else source, "--ignore-scripts")
    # Do not print the profile, as it can include user configuration.
    resolved = run("dsh", "--profile", profile, "--dump-config", capture=True)
    if bool(re.search(r"^\s*- id: x-personal-ops\s*$", resolved, re.M)) == remove:
        raise ValueError("DeepSeek Harness profile verification failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?", choices=["auto", "all", *HOSTS], default="auto")
    parser.add_argument("--profile", default="web", choices=["web","headless","desktop","acp"])
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    targets = list(HOSTS) if args.target in ("auto","all") else [args.target]
    missing = [h for h in targets if not shutil.which(HOSTS[h])]
    if missing:
        print("Missing from PATH", ", ".join(HOSTS[h] for h in missing), file=sys.stderr)
        if args.target != "auto":
            return 1
    targets = [h for h in targets if h not in missing]
    if not targets:
        return 1
    if not args.uninstall:
        deploy()
    failed = []
    for host in targets:
        try:
            if host == "deepseek":
                deepseek(args.profile, args.uninstall)
            else:
                marketplace(host, args.uninstall)
            print(host, "Unregistered" if args.uninstall else "Installed and verified", flush=True)
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            print(host, exc, file=sys.stderr)
            failed.append(host)
    return int(bool(failed))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
