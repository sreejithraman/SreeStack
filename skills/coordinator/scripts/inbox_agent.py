"""Install a per-user Mac sync job with a stable copy outside the checkout."""
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import sys
import time

from inbox import WEB_FILES, destination

BASE = Path.home() / ".local/state/sreestack-inbox"
LABEL = "local.sreestack.inbox"
FILES = ("inbox.py", "inbox_sync.py", "record.py", "render_dashboard.py", "updates.py",
         *WEB_FILES, "install_inbox.sh", "inbox_agent.py")


def install():
    destination()
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    shutil.copytree(Path(__file__).with_name("type"), BASE / "type", dirs_exist_ok=True)
    for filename in FILES:
        shutil.copy2(Path(__file__).with_name(filename), BASE / filename)
    (BASE / "deploy-pending").touch()
    plist = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(dict(
        Label=LABEL, RunAtLoad=True, StartInterval=60,
        ProgramArguments=[sys.executable, str(BASE / "inbox_agent.py"), "run"],
        EnvironmentVariables=dict(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"),
        StandardErrorPath=str(BASE / "agent.log"), StandardOutPath=str(BASE / "agent.log"))))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain + "/" + LABEL], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, plist], check=True)


def run():
    pending = BASE / "deploy-pending"
    if pending.exists():
        import json
        state = json.loads(subprocess.check_output(["tailscale", "status", "--json"]))
        target = destination()
        if not any(peer.get("DNSName", "").rstrip(".") == target.dns and peer["Online"]
                   for peer in state["Peer"].values()):
            return
        attempt = BASE / "last-attempt"
        if attempt.exists() and attempt.stat().st_mtime > pending.stat().st_mtime and time.time() - attempt.stat().st_mtime < 1800:
            return
        attempt.touch()
        subprocess.run(["bash", str(BASE / "install_inbox.sh")], timeout=120, check=True)
        pending.unlink()
    subprocess.run([sys.executable, str(BASE / "inbox_sync.py")], check=True)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["install"]:
        install()
    elif sys.argv[1:] == ["run"]:
        run()
