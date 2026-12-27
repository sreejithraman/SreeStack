"""Install a per-user Mac sync job with a stable copy outside the checkout."""
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import sys

from inbox import destination

BASE = Path.home() / ".local/state/sreestack-inbox"
LABEL = "local.sreestack.inbox"
FILES = ("inbox.py", "inbox_sync.py", "record.py", "render_dashboard.py", "updates.py")


def install():
    destination()
    subprocess.run(["bash", str(Path(__file__).with_name("install_inbox.sh"))], timeout=120, check=True)
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    for filename in FILES:
        shutil.copy2(Path(__file__).with_name(filename), BASE / filename)
    plist = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    plist.parent.mkdir(parents=True, exist_ok=True)
    env = dict(PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    if os.environ.get("XDG_STATE_HOME"):
        env["XDG_STATE_HOME"] = os.environ["XDG_STATE_HOME"]
    plist.write_bytes(plistlib.dumps(dict(
        Label=LABEL, RunAtLoad=True, StartInterval=60, Umask=0o077,
        ProgramArguments=[sys.executable, str(BASE / "inbox_sync.py")],
        EnvironmentVariables=env,
        StandardErrorPath=str(BASE / "agent.log"), StandardOutPath=str(BASE / "agent.log"))))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain + "/" + LABEL], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", domain, plist], check=True)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] != ["install"]:
        sys.exit("usage: inbox_agent.py install")
    install()
