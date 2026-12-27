"""Run on the T3 machine. Upload only opted-in programs, never remote commands."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import inbox
from record import chief_thread_id, t3_thread
from render_dashboard import ACTIVE, held

ROOT = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "coordinator/programs"
REMOTE = ".local/state/sreestack-inbox"
SSH = ["ssh", "-oBatchMode=yes", "-oConnectTimeout=6"]


def deliver(data, message, thread, send):
    if thread.get("pendingRequestCount") != 0 or thread.get("waitingForInput"):
        return False
    for _, item, key in inbox.items(data):
        if key == message["key"] and item["id"] == message["item"]:
            send("Private inbox submission. Check ID against prior submissions before acting. "
                 "Only an answer can settle a decision. For questions update the explanation, "
                 "for feedback route a linked correction within scope. Respect existing holds. "
                 + json.dumps(message, ensure_ascii=False))
            return True
    return False


def snapshot(folder, target):
    raw = subprocess.check_output(["git", "-C", folder, "show", "HEAD:program.json"])
    state = json.loads(raw)
    if state.get("hosting", "").rstrip("/") != target.url:
        return None, {}
    data = {k: state.get(k) for k in ("title", "goal", "next", "chief")}
    data["work"] = [{k: v for k, v in row.items() if k in (
        "id", "title", "repo", "description", "state", "results", "evidence", "blocked", "blockedBy")}
        for row in state["work"]]
    paused = held(state["decisions"])
    data["decisions"] = [d for d in state["decisions"] if d["status"] == "open"]
    data["held"] = sorted(held(data["decisions"]))
    data["active"] = [row["id"] for row in state["work"]
                      if row["state"] in ACTIVE and row["id"] not in paused
                      and not row.get("blocked") and not row.get("blockedBy")]
    files = {}
    for group, item, _ in inbox.items(data):
        images = list(item.get("pictures", {}).get("images", []))
        images.extend(o for o in item.get("options", []) if o.get("image"))
        media = []
        for image in images:
            name = Path(image["image"]).name
            if not inbox.MEDIA.fullmatch(name):
                raise ValueError(name)
            path = folder / "files" / name
            if path.resolve().parent != folder / "files" or not hashlib.sha256(path.read_bytes()).hexdigest().startswith(path.stem):
                raise ValueError(name)
            files[name] = path
            media.append(dict(file=name, caption=image.get("caption") or image.get("label")))
        extra = folder.parent / "visuals" / group / item["id"]
        if extra.resolve().parent == folder.parent / "visuals" / group and extra.is_dir():
            for path in sorted(extra.iterdir()):
                if not path.is_file() or path.is_symlink():
                    continue
                if path.name == "reply.txt":
                    item["explanation"] = path.read_text()
                    continue
                name = hashlib.sha256(path.read_bytes()).hexdigest() + path.suffix.lower()
                if inbox.MEDIA.fullmatch(name):
                    files[name] = path
                    media.append(dict(file=name, caption=path.stem))
        item["media"] = media
    return data, files


def notify(chief, text):
    cli = os.environ.get("T3CODE_CLI_PATH", "t3")
    subprocess.run([cli, "thread", "send", "--json", chief, "-"], input=text,
                   text=True, timeout=60, check=True, stdout=subprocess.DEVNULL)


def exchange(target, name, data, delivered):
    return json.loads(subprocess.check_output(
        SSH + [target.peer, "python3", REMOTE + "/inbox.py", "exchange"], timeout=30, text=True,
        input=json.dumps(dict(name=name, data=data, delivered=delivered))))


def sync(folder, target):
    data, files = snapshot(folder, target)
    if data is None:
        return
    container = folder.parent
    name = container.name
    receipts = container / "inbox-receipts"
    receipts.mkdir(exist_ok=True)
    for filename, path in files.items():
        marker = receipts / filename
        if not marker.exists():
            subprocess.run(["scp", "-q", "-oBatchMode=yes", str(path), f"{target.peer}:{REMOTE}/media/{filename}"],
                           timeout=180, check=True)
            marker.touch()
    pending = exchange(target, name, data, [])
    chief = chief_thread_id(data["chief"])
    if not chief or not pending:
        return
    delivered = []
    for msg in pending:
        receipt = receipts / inbox.digest(msg)
        if msg["id"] != inbox.digest([name, msg["key"], msg["action"], msg["text"]]):
            raise ValueError("Invalid submission ID")
        if not receipt.exists():
            if snapshot(folder, target)[0] != data:
                break
            def send(text):
                source = receipts / (msg["id"] + ".json")
                source.write_text(json.dumps(msg))
                text += f" Verify submission against {source} for program {name}."
                notify(chief, text)
            if not deliver(data, msg, t3_thread(chief), send):
                continue
            receipt.touch()
        delivered.append(msg["id"])
    if delivered:
        exchange(target, name, data, delivered)


def verify(name, identity):
    if Path(name).name != name or len(identity) != 64 or not all(c in "0123456789abcdef" for c in identity):
        raise ValueError("Invalid program or submission")
    container = ROOT / name
    msg = json.loads((container / "inbox-receipts" / (identity + ".json")).read_text())
    data, _ = snapshot(container / "record", inbox.destination())
    if data and identity == inbox.digest([name, msg["key"], msg["action"], msg["text"]]):
        for _, item, key in inbox.items(data):
            if key == msg["key"] and item["id"] == msg["item"]:
                print(json.dumps(dict(chief=data["chief"], submission=msg)))
                return
    raise ValueError("Stale or mismatched submission")


if __name__ == "__main__":
    if sys.argv[1:2] == ["verify"]:
        verify(*sys.argv[2:])
        sys.exit(0)
    target = inbox.destination()
    for file in sorted(ROOT.glob("*/record/program.json"), reverse=True):
        try:
            sync(file.parent, target)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            print(file, exc, file=sys.stderr)
