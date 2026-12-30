"""Translate observed program facts for the optional Blood assessment."""
import hashlib
import json
from pathlib import Path
import subprocess

import render_dashboard as dashboard


def run_engine(facts, *args):
    try:
        process = subprocess.run(["blood", "run", "engine.blood", "--", *args], cwd=Path(__file__).parent,
                                 input=json.dumps(facts), text=True, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("Cannot run Coordinator engine. Check blood -V and the compiler installation.") from error
    if process.returncode:
        raise ValueError("Blood assessment failed. Verify the Blood version and input schema.")
    return json.loads(process.stdout)


def snapshot(state, result):
    facts = {}
    for row in state["work"]:
        work = {key: value for key, value in row.items() if key not in {"checkedAt", "owner"}}
        work["owner"] = {key: value for key, value in row.get("owner", {}).items() if key != "seen"}
        facts[row["id"]] = [work]
        seen = row.get("owner", {}).get("seen", {})
        facts[row["id"]].append((seen.get("state"), seen.get("approvals")))
    for landing in state.get("landings", []):
        for key in landing["work"]:
            facts[key].append((landing["id"], landing["state"]))
    for group in ("runnable", "working", "waiting", "attention"):
        for entry in result[group]:
            if entry["kind"] != "stale":
                facts.setdefault(entry["id"], []).append((group, entry["kind"], entry["text"]))
    return {key: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
            for key, value in facts.items()}


def shadow(state, threads, result, baseline=None):
    waits = {entry.get("work") for entry in state.get("waits", [])}
    rows = []
    for row in state["work"]:
        if row["state"] in dashboard.TERMINAL:
            continue
        key = row["id"]
        thread = threads.get(key)
        rows.append(dict(
            id=key, phase=row["state"], required=row.get("required") is not False,
            blocked=bool(row.get("blocked")), dependencies=bool(dashboard.unsatisfied(state, row)),
            halt=bool(dashboard.blocking_decisions(state, key, dashboard.HALTING)),
            decision=bool(dashboard.blocking_decisions(state, key)),
            pending=bool(dashboard.pending_landing(state, key)), land=dashboard.effective_finish(row) == "land",
            running=dashboard.live(thread), observed=thread is not dashboard.UNOBSERVED,
            waiting=key in waits or bool(dashboard.waits_on_need(state, row))))
    actions = [f"{entry['kind']} {entry['id']}" for entry in result["runnable"]
               if entry["kind"] in {"start", "release", "idle owner"}]
    current = snapshot(state, result)
    prior = baseline or {}
    changes = [dict(id=key, before=prior.get(key, ""), after=current.get(key, ""))
               for key in sorted(prior.keys() | current.keys())]
    actual = run_engine(dict(work=rows, snapshots=changes, other_actions=len(actions) != len(result["runnable"]),
                             waiting=bool(result["waiting"]),
                             held=any(map(dashboard.is_held_bounce, state["decisions"]))))
    return {"changed": actual.pop("changed"), "matches": actual == dict(actions=actions, verdict=result["verdict"]), "blood": actual}
