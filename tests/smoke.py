"""Exercise real plugin CLIs with temporary homes. No live X or model calls."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[1]
ID = "x-personal-ops@x-personal-ops-local"


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True, timeout=180).stdout


def codex_skill():
    with subprocess.Popen(["codex", "app-server"], text=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as process:
        def request(method, params, ident=None):
            row = dict(jsonrpc="2.0", method=method, params=params)
            if ident is not None:
                row["id"] = ident
            print(json.dumps(row), file=process.stdin, flush=True)
            if ident is not None:
                for line in process.stdout:
                    msg = json.loads(line)
                    if msg.get("id") == ident:
                        return msg["result"]
                raise AssertionError("Codex app-server closed")
        try:
            request("initialize", {"clientInfo":{"name":"xpo_check","version":"0.1.0"}}, 1)
            request("initialized", {})
            data = request("skills/list", {"cwds":[os.getcwd()],"forceReload":True}, 2)
            found = [s for s in data["data"][0]["skills"] if s.get("pluginId") == ID and s["enabled"]]
            assert [s["name"] for s in found] == ["x-personal-ops:x-daily-report"]
            return Path(found[0]["path"]).parent
        finally:
            process.terminate()


def smoke(work):
    for key in ["HOME","CLAUDE_CONFIG_DIR","CODEX_HOME","DSH_HOME","DSH_AGENTS_HOME",
                "XDG_CONFIG_HOME","XDG_CACHE_HOME","XDG_DATA_HOME","XDG_STATE_HOME"]:
        directory = work / key
        directory.mkdir()
        os.environ[key] = str(directory)
    os.environ["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.chdir(work)
    for tool in ["claude","codex","dsh","node","pnpm"]:
        print(tool, run(tool, "--version").strip())
    for _ in range(2):
        print(run(sys.executable, ROOT/"install.py", "all"))
    claude = json.loads(run("claude","plugin","list","--json"))
    installed = [p for p in claude if p["id"] == ID and p["enabled"]]
    assert len(installed) == 1
    assert "x-daily-report" in run("claude","plugin","details",ID)
    assert "name: x-personal-ops" in run("dsh","web","--dump-config")
    assert "--no-open" in run("dsh","web","--help")
    dirs = {
        "Claude": Path(installed[0].get("readFromFolder") or installed[0]["installPath"]) / "skills/x-daily-report",
        "Codex": codex_skill(),
        "DeepSeek": Path(run("node",ROOT/"tests/probe-deepseek.mjs",shutil.which("dsh")).strip()),
    }
    python = work / "HOME/.local/share/x-personal-ops/venv/bin/python"
    fixture = work / "input.json"
    fixture.write_text(json.dumps(dict(handle="fixture", mode="public", followers=12,
                                       as_of="2026-01-01T12:00+00:00", day={"date":"2026-01-01"})))
    digests = {"zh": set(), "en": set()}
    for host, path in dirs.items():
        assert work.resolve() in path.resolve().parents
        assert (path/"SKILL.md").read_bytes() == (ROOT/"skills/x-daily-report/SKILL.md").read_bytes()
        for lang in digests:
            png = work / f"{host}.{lang}.png"
            run(python, "-B", path/"scripts/report.py", fixture, png, "--lang", lang)
            img = png.read_bytes()
            assert img.startswith(b"\x89PNG") and int.from_bytes(img[16:20],"big")==2400
            assert int.from_bytes(img[20:24],"big")==3000
            digests[lang].add(sha256(img).digest())
        print(host, "zh + en 2400 × 3000 OK")
    assert len(digests["zh"]) == len(digests["en"]) == 1
    assert digests["zh"] != digests["en"]
    print(run(sys.executable, ROOT/"install.py", "all", "--uninstall"))
    assert ID not in run("claude","plugin","list","--json")
    assert ID not in run("codex","plugin","list","--json")
    assert "x-personal-ops" not in run("dsh","web","--dump-config")
    print("All three installs, reloads, renders and removals passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="xpo-smoke-") as location:
        smoke(Path(location))
