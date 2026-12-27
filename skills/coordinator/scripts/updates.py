"""Coalesce committed program changes for one on-demand T3 automation."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

import inbox
from render_dashboard import at_stop, committed, digest, layout, revision


def path(record):
    return record.seen_file().with_name("coordinator-updates.json")


@contextmanager
def locked(file):
    with file.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(file.read_text()) if file.exists() else {}
        before = json.dumps(data)
        yield data
        if json.dumps(data) != before:
            temp = file.with_suffix(".tmp")
            temp.write_text(json.dumps(data) + "\n")
            temp.replace(file)


def require(identity):
    from record import chief_matches
    if not chief_matches(os.environ.get("T3CODE_THREAD_ID"), identity):
        raise ValueError("Wrong T3 thread for this operation")


def bind(record, task):
    from record import chief_thread_id, chief_matches
    with locked(path(record)) as data:
        state = committed(record.file)
        ops = chief_thread_id(state["chief"])
        pin = task.get("boundThreadId")
        require(pin)
        if (data or state["work"] or state["decisions"] or record.dirty() or not ops or chief_matches(pin, ops)
                or record.git("rev-list", "--count", "HEAD").strip() != "1"):
            raise ValueError("Bind once to an empty, committed program with separate Operations")
        if (task.get("enabled") is not False or task.get("sendMode") != "queue" or task.get("blockedByPolicy")
                or task.get("freshSession") is not False or task.get("schedule", {}).get("type") != "interval"
                or not task.get("scheduledTaskId") or task.get("nextRunAt")):
            raise ValueError("Expected a paused, queued automation bound to this conversation")
        data.update(operations=ops, coordinator=pin, task=task["scheduledTaskId"],
                    previous={}, pending={}, staged={}, flags=[], lease=None)


def check_route(data, state):
    from record import chief_thread_id
    if not data or chief_thread_id(state["chief"]) != data["operations"]:
        raise ValueError("Missing ensemble binding or Operations changed. Check the route before dispatch.")


def facts(record, state, previous, done):
    current = {"decision/" + d["id"]: dict(kind="decision", id=d["id"], revision=revision(d))
               for d in state["decisions"] if d["status"] == "open"}
    for row in state["work"]:
        key = row["id"]
        if row["state"] in {"done", "landed"}:
            current["finished/" + key] = None
            if any(inbox.pictures(row)) or any(p.name != "reply.txt" for p in
                                               inbox.visual_files(record.file.parent, "work", key)):
                current["visual/" + key] = dict(kind="visual", id=key)
        elif row["state"] != "scrapped" and ("finished/" + key in previous or "regression/" + key in previous):
            current["regression/" + key] = dict(kind="regression", id=key)
    if done and state["work"] and all(at_stop(row) for row in state["work"]):
        current["complete"] = dict(kind="complete")
    return current


def events(data):
    pending = list(data["pending"].values())
    images = sorted(item["id"] for item in pending if item["kind"] == "visual")
    batch = [item for item in pending if item["kind"] != "visual"]
    if len(images) >= 2 or (images and "complete" in data["pending"]):
        batch.append(dict(kind="review", work=images))
    return batch


def due(data):
    if not events(data):
        return None
    if not data["lease"]:
        return "claim"
    if data["lease"].get("snapshot") or time.time() - data["lease"]["at"] > 1800:
        return "check-delivery"
    return None


def reminder(record, state):
    file = path(record)
    if file.exists():
        with locked(file) as data:
            check_route(data, state)
            return due(data) or ("in-flight" if data["lease"] else None)


def discard_stale_confirmations(pending, current):
    for key, event in list(pending.items()):
        if event["kind"] == "confirmation":
            decision = current.get("decision/" + event["id"])
            if not decision or decision["revision"] != event["revision"]:
                del pending[key]


def scan(record, state, done):
    file = path(record)
    if not file.exists():
        return None
    with locked(file) as data:
        check_route(data, state)
        require(data["operations"])
        previous, pending = data["previous"], data["pending"]
        current = facts(record, state, previous, done)
        if "complete" in previous and "complete" not in current:
            data["lease"] = None
        for key in previous.keys() - current.keys():
            pending.pop(key, None)
        for key, value in current.items():
            if value and value != previous.get(key):
                pending[key] = value
        if "complete" in pending:
            data["completionRevision"] = digest(layout(state))
        pending.update(data["staged"])
        discard_stale_confirmations(pending, current)
        data["staged"].clear()
        if not events(data):
            data["lease"] = None
        data["previous"] = current
        return due(data)


def action(record, command, token=None, kind=None, work=None, key=None):
    with locked(path(record)) as data:
        state = committed(record.file)
        check_route(data, state)
        require(data["coordinator" if command == "read" else "operations"])
        lease, pending = data["lease"], data["pending"]
        if command == "request":
            from inbox_sync import verify
            receipt = verify(record.file.parent.parent.name, key)
            msg = receipt["submission"]
            decision = next((d for d in state["decisions"] if d["id"] == msg["item"] and d["status"] == "open"), None)
            if msg["action"] != "answer" or not decision or receipt["chief"] != state["chief"]:
                raise ValueError("Expected a current answer for this program")
            identity = "confirmation/" + key
            if identity not in data["flags"]:
                data["flags"].append(identity)
                data["staged"]["confirmation/" + msg["item"]] = dict(
                    kind="confirmation", id=msg["item"], key=key, revision=revision(decision))
        elif command == "flag":
            if kind not in ("milestone", "risk") or not re.fullmatch(r"[a-z0-9-]{1,64}", key or ""):
                raise ValueError("Use a stable event key and milestone or risk")
            if work not in {row["id"] for row in state["work"]}:
                raise ValueError("Reference a committed work ID")
            identity = f"{kind}/{work}/{key}"
            if identity not in data["flags"]:
                data["flags"].append(identity)
                data["staged"][identity] = dict(kind=kind, id=work, key=key)
        elif command == "claim":
            if due(data) != "claim":
                return None
            lease = data["lease"] = dict(token=uuid.uuid4().hex, at=time.time())
        elif command == "read":
            if not lease or "snapshot" in lease:
                return None
            # Only a passing turn-end can certify a changed record as complete.
            if "complete" in pending and data.get("completionRevision") != digest(layout(state)):
                del pending["complete"]
                data["previous"].pop("complete", None)
            current = facts(record, state, data["previous"], "complete" in data["previous"])
            for k in list(pending):
                if k in data["previous"] and pending[k] != current.get(k):
                    del pending[k]
            discard_stale_confirmations(pending, current)
            batch = events(data)
            review = any(e["kind"] == "review" for e in batch)
            lease["snapshot"] = {k: v for k, v in pending.items() if review or v["kind"] != "visual"}
            if not batch:
                data["lease"] = None
            return dict(events=batch, token=lease["token"])
        elif command in ("confirm", "retry"):
            if not lease or token != lease["token"]:
                raise ValueError("Stale delivery token")
            if command == "confirm":
                if not lease.get("snapshot"):
                    raise ValueError("The conversation has not read this batch")
                for k, event in lease["snapshot"].items():
                    if pending.get(k) == event:
                        del pending[k]
            data["lease"] = None
            return due(data)
        return dict(task=data["task"], coordinator=data["coordinator"], token=lease and lease["token"],
                    due=due(data), events=events(data),
                    batch=events({"pending": lease["snapshot"]}) if lease and "snapshot" in lease else None)


if __name__ == "__main__":
    from record import Record
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("bind", "flag", "request", "claim", "read", "confirm", "retry", "status"))
    parser.add_argument("--state", type=Path, required=True)
    for name in ("token", "kind", "work", "key"):
        parser.add_argument("--" + name)
    args = parser.parse_args()
    try:
        record = Record(args.state)
        if args.command == "bind":
            bind(record, json.load(sys.stdin))
        else:
            print(json.dumps(action(record, args.command, args.token, args.kind, args.work, args.key)))
    except (ValueError, OSError) as error:
        sys.exit(f"refused: {error}")
