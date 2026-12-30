"""Install a per-user sync job with a stable copy outside the checkout."""
import json
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import sys

from inbox import destination

BASE = Path.home() / ".local/state/sreestack-inbox"
LABEL = "local.sreestack.inbox"
UNIT = "sreestack-inbox-sync"
FILES = ("inbox.py", "inbox_sync.py", "record.py", "engine.py", "engine.blood", "render_dashboard.py", "updates.py")


def launchd(command):
    plist = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    plist.parent.mkdir(parents=True, exist_ok=True)
    env = dict(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    if os.environ.get("XDG_STATE_HOME"):
        env["XDG_STATE_HOME"] = os.environ["XDG_STATE_HOME"]
    plist.write_bytes(plistlib.dumps(dict(
        Label=LABEL, RunAtLoad=True, StartInterval=60, Umask=0o077,
        ProgramArguments=command, EnvironmentVariables=env,
        StandardErrorPath=str(BASE / "agent.log"), StandardOutPath=str(BASE / "agent.log"))))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain + "/" + LABEL], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, plist], check=True)


def quoted(value):
    if any(ord(char) < 32 for char in value):
        raise ValueError("Control character in a sync job path")
    return '"' + value.replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"') + '"'


def t3_cli():
    # T3CODE_CLI_PATH can name one T3 version, which an update removes.
    cli = shutil.which("t3") or shutil.which(os.environ.get("T3CODE_CLI_PATH", ""))
    if not cli:
        sys.exit("No T3 CLI on PATH. Replies could not reach the coordinator.")
    return cli


def systemd(command, cli):
    env = dict(T3CODE_CLI_PATH=cli)
    if os.environ.get("XDG_STATE_HOME"):
        env["XDG_STATE_HOME"] = os.environ["XDG_STATE_HOME"]
    log = "append:" + quoted(str(BASE / "agent.log"))[1:-1]
    folder = Path.home() / ".config/systemd/user"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (UNIT + ".service")).write_text("\n".join((
        "[Unit]", "Description=SreeStack coordinator inbox sync",
        "[Service]", "Type=oneshot", "UMask=0077", "TimeoutStartSec=600",
        *("Environment=" + quoted(f"{key}={value}") for key, value in env.items()),
        "ExecStart=" + " ".join(quoted(part).replace("$", "$$") for part in command),
        "StandardOutput=" + log, "StandardError=" + log, "")))
    (folder / (UNIT + ".timer")).write_text("\n".join((
        "[Unit]", "Description=Run SreeStack coordinator inbox sync every minute",
        "[Timer]", "OnActiveSec=1", "OnUnitActiveSec=60", "AccuracySec=5",
        "[Install]", "WantedBy=timers.target", "")))
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", UNIT + ".timer"], check=True)
    subprocess.run(["systemctl", "--user", "restart", UNIT + ".timer"], check=True)


def install():
    target = destination()
    mac = sys.platform == "darwin"
    cli = None if mac else t3_cli()
    subprocess.run(["bash", str(Path(__file__).with_name("install_inbox.sh"))], timeout=120, check=True)
    status = json.loads(subprocess.check_output(["tailscale", "status", "--json"], text=True))
    local = status["Self"].get("DNSName", "").rstrip(".") == target.dns
    # BASE/inbox.py is the server's release link on the inbox host.
    folder = BASE if mac and not local else BASE / "sync"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for filename in FILES:
        shutil.copy2(Path(__file__).with_name(filename), folder / (filename + ".new"))
    for filename in FILES:
        (folder / (filename + ".new")).replace(folder / filename)
    command = [sys.executable, str(folder / "inbox_sync.py"), *(["--local", target.dns] if local else [])]
    if mac:
        launchd(command)
    else:
        systemd(command, cli)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] != ["install"]:
        sys.exit("usage: inbox_agent.py install")
    install()
