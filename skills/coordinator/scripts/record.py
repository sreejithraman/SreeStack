#!/usr/bin/env python3
"""Record program events in program.json, commit each one, and render the command center.

Each event command refuses an uncommitted program.json change, stamps the time
from this machine's clock, changes only what its event changes, validates,
commits, and renders. `status` reads PRs through `gh` and owner threads through
the T3 CLI. With --turn-end it commits nothing and fails while the verdict is
runnable, the record is dirty, an owner's thread state differs from the record,
or the page is behind. With --heartbeat it
commits nothing and says whether the coordinator should wake.
"""

import argparse
import contextlib
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import updates
from urllib.parse import unquote, urlsplit

from render_dashboard import (ACTIVE, APPROVAL_KEYS, FAILURE_KINDS, BOUNCED_ENTRY, DECISION_KEYS, DISCOVERY_IMPACTS, FINISH_LINES, GRANT, HALTING, IMAGE_SUFFIXES, LAYER_KEYS,
                              LIVE_LAYERS, OWNER_KEYS, OPTION_KEYS, PENDING_LANDINGS, PHASES, PICTURE_SHAPES,
                              PROGRAM_KEYS, READY_LAYERS, RESERVED_CLASSES, STALE_HOURS, STATES, TERMINAL, WORK_KEYS,
                              UntriagedAsks, assess, awaiting_decision, blocking_decisions, check_pictures, committed, content_name,
                              dead_base, effective_finish, fields, git, git_env, known_keys, layout, now, observation,
                              page_files, parse_time, pending_landing, place, quoted, recorded_threads, records,
                              revision, stage_page, untriaged_decisions, unsatisfied, url, validate)


VERDICTS = ("pass", "fail", "blocked", "untested")
REPORT_KEYS = ("outcome", "state", "finishLine", "layers", "proof", "shown", "asks", "followups", "waits", "blocked")
ASK_KEYS = ("id", "question", "context", "pictures", "meanwhile", "recommendation", "options", "weight", "phase", "links", "supersedes")
FOLLOWUP_KEYS = ("id", "text", "evidence", "impact", "thread")
DISCOVERY_KEYS = ("id", "date", "origin", "work", "impact", "text", "evidence", "thread", "reply", "route", "status")
ROUTES = {
    "top-level": "`t3_thread_send` to the coordinator",
    "adopted": "`t3_thread_send` to the coordinator",
    "delegated": "End its turn with the report; the coordinator watches its PR",
}
REPORT_BLOCK = re.compile(r"\A\s*```json[ \t]*\n(.*?)\n```", re.S)
DECISION_LINE = re.compile(r'^Decision ("(?:[^"\\]|\\.)*") \(revision ([0-9a-f]+)\)(?:: (.*)| in .*)$')
CHOICE_LINE = re.compile(r'^I choose option (\d+): ("(?:[^"\\]|\\.)*")$')
THREAD_URL_RE = re.compile(r"(?:t3-thread://|https?://[^\s)>\]]+/threads/)[^\s)>\]]+")
CHIEF_MAX_RUNS = 400
CHIEF_MAX_ITEMS = 8000
TAKEOVER_LAND_STATES = ("cancelling", "withdrawn", "landed")
SKILL_DIR = Path(__file__).resolve().parents[1]


def ref(filename, anchor=None):
    """Absolute path to a coordinator reference section for just-in-time pointers."""
    target = SKILL_DIR / "references" / filename
    return f"{target}#{anchor}" if anchor else str(target)


class Refused(Exception):
    """The command changed nothing; its message says why."""



def put(row, key, value, order):
    """Set a field; a new one goes where the schema lists it, so the diff adds one line."""
    if key not in row:
        rank = {name: index for index, name in enumerate(order)}
        items = list(row.items())
        position = next((index for index, (name, _) in enumerate(items) if rank.get(name, len(order)) > rank[key]),
                        len(items))
        items.insert(position, (key, value))
        row.clear()
        row.update(items)
    else:
        row[key] = value


def work_row(state, identity):
    row = next((row for row in state["work"] if row["id"] == identity), None)
    if row is None:
        raise Refused(f"no work {identity}")
    return row


def decision_row(state, identity):
    row = next((row for row in state["decisions"] if row["id"] == identity), None)
    if row is None:
        raise Refused(f"no decision {identity}")
    return row



MAX_NEXT_CHARS = 280


LINE_SEPARATORS = ("\n", "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")


def check_next(value):
    stripped = value.strip()
    if not stripped or any(sep in value for sep in LINE_SEPARATORS) or len(stripped) > MAX_NEXT_CHARS:
        raise Refused(
            f"next must be one short line (at most {MAX_NEXT_CHARS} characters) stating what happens next, "
            "not a history log; keep history in git commits, work rows, or reports"
        )
    return stripped


def set_next(state, value):
    if value is not None:
        state["next"] = check_next(value)


def check_hosting(value):
    if urlsplit(url(value, "hosting")).fragment.lower() == "no_universal_links":
        raise Refused(
            "hosting must not include #no_universal_links; keep the bare URL in program.json "
            "and append #no_universal_links only when sharing a Claude artifact link with the user"
        )
    return value


def build_init_state(title, goal, chief, request_text, next_action=None, request_sources=None, finish_line=None, hosting=None):
    """Build a fresh, validated program record."""
    request = {"text": request_text}
    if request_sources:
        request["sources"] = list(request_sources)
    state = {"title": title, "goal": goal}
    if finish_line:
        state["finishLine"] = finish_line
    state["chief"] = chief
    if hosting:
        state["hosting"] = check_hosting(hosting)
    state["next"] = check_next(next_action) if next_action is not None else "Start ready outcomes"
    state["request"] = request
    state["decisions"] = []
    state["work"] = []
    return validate(state)


def update_grant(state, at, source=None, start_rule=None, resolve_rule=None, user_rule=None,
                 heartbeat_rule=None, landing_rule=None, hosting=None, finish_line=None):
    """Set or update program grant, landing authority, hosting URL, or program finish line."""
    authority_values = (("start", start_rule), ("resolve", resolve_rule), ("user", user_rule))
    grant_values = (*authority_values, ("heartbeat", heartbeat_rule))
    touched_authority = any(value is not None for _, value in authority_values) or finish_line is not None or landing_rule is not None
    touched_grant = any(value is not None for _, value in grant_values) or (source is not None and landing_rule is None)
    if not (touched_grant or landing_rule is not None or hosting is not None or finish_line is not None):
        raise Refused("grant needs at least one field to set (--start, --resolve, --user, --heartbeat, --landing, --hosting, or --finish-line)")
    if touched_authority and not source:
        raise Refused("changing grant authority (--start, --resolve, --user, --landing, or --finish-line) needs --source: the user's message that authorized it")
    parts = []
    if touched_grant:
        grant = copy.deepcopy(state.get("grant", {}))
        order = (*GRANT, "heartbeat")
        if "date" not in grant or source is not None:
            put(grant, "date", at, order)
        if source is not None:
            put(grant, "source", source, order)
        for key, value in grant_values:
            if value is not None:
                put(grant, key, value, order)
        put(state, "grant", grant, PROGRAM_KEYS)
        parts.append("grant")
    if landing_rule is not None:
        put(state, "landingAuthority", {"date": at, "source": source, "text": landing_rule}, PROGRAM_KEYS)
        parts.append("landingAuthority")
    if hosting is not None:
        put(state, "hosting", check_hosting(hosting), PROGRAM_KEYS)
        parts.append("hosting")
    if finish_line is not None:
        put(state, "finishLine", finish_line, PROGRAM_KEYS)
        parts.append("finishLine")
    if touched_authority:
        for decision in state.get("decisions", []):
            if decision["status"] == "open":
                decision.pop("batchable", None)
    return f"update {', '.join(parts)}", []


def parse_blocks(entries):
    blocks = []
    for raw in entries:
        if ":" not in raw:
            raise Refused(f"--block {raw!r} must be WORK_ID:PHASE (phase: {', '.join(PHASES)})")
        work_id, phase = raw.rsplit(":", 1)
        blocks.append({"id": work_id, "phase": phase})
    return blocks


def archive_decision_history(row, at, note):
    """End this opening's batch eligibility and preserve any settled answer in rationale."""
    row.pop("batchable", None)
    pieces = []
    if row.get("rationale"):
        pieces.append(row["rationale"])
    if "answer" in row:
        earlier = f"{at}: prior {row['status']} answer {json.dumps(row.pop('answer'), ensure_ascii=False)}"
        if "basis" in row:
            earlier += f" (basis: {row.pop('basis')})."
        elif "answerSource" in row:
            earlier += f" (source: {row.pop('answerSource')})."
        else:
            earlier += "."
        pieces.append(earlier)
    else:
        row.pop("basis", None)
        row.pop("answerSource", None)
    pieces.append(f"{at}: {note}")
    put(row, "rationale", " ".join(pieces), DECISION_KEYS)


def reopen_decision(state, at, identity, why, blocks=None):
    """Reopen a resolved or answered decision; keep its prior answer in rationale."""
    row = decision_row(state, identity)
    if row["status"] not in {"resolved", "answered"}:
        raise Refused(f"{identity} is {row['status']}; only a resolved or answered decision can be reopened")
    archive_decision_history(row, at, f"reopened: {why}")
    row["status"] = "open"
    put(row, "reopened", row.get("reopened", 0) + 1, DECISION_KEYS)
    row.pop("applied", None)
    by_id = {item["id"]: item for item in state["work"]}
    notes = []
    if blocks is not None:
        put(row, "blocks", parse_blocks(blocks), DECISION_KEYS)
    elif "blocks" in row:
        landed = [entry["id"] for entry in row["blocks"] if by_id.get(entry["id"], {}).get("state") in TERMINAL]
        kept = [entry for entry in row["blocks"] if entry["id"] not in landed]
        if kept:
            row["blocks"] = kept
        else:
            row.pop("blocks", None)
        if landed:
            notes.append(f"dropped terminal blocks ({', '.join(landed)}); add a follow-up outcome if landed work needs changes")
    affected = ", ".join(entry["id"] for entry in row.get("blocks", []))
    notes.append(
        f"for any affected pending landing, move it to --to cancelling first before notifying affected owners "
        f"({affected or 'if any'}) and confirming forge cancellation to withdraw "
        f"(see {ref('decisions.md', 'reopen')} and {ref('landing.md', 'withdraw-a-release')})"
    )
    return f"{identity} reopened", notes


def bounce_chain(state, identity):
    """Return (prior_bounces, chain_ids) walking structured supersedes ancestors."""
    by_id = {d["id"]: d for d in state["decisions"]}
    row, chain, prior_bounces = by_id[identity], [identity], 0
    while parent := by_id.get(row.get("supersedes")):
        chain.append(parent["id"])
        if parent["status"] == "bounced" or BOUNCED_ENTRY.search(parent.get("rationale", "")):
            prior_bounces += 1
        row = parent
    return prior_bounces, chain


def bounce_decision(state, at, identity, missing, hold=False, unblock=False):
    """Bounce an incomplete, premature, or self-serviceable ask back to its owner."""
    row = decision_row(state, identity)
    if row["status"] not in {"untriaged", "open"}:
        raise Refused(f"{identity} is {row['status']}; only an untriaged or open decision can be bounced")
    if row.get("reopened"):
        raise Refused(f"{identity} was reopened by the user and stays with the user")
    prior_bounces, chain = bounce_chain(state, identity)
    if prior_bounces >= 2:
        raise Refused(
            f"{identity} already has {prior_bounces} prior bounces in its supersedes chain ({' -> '.join(chain)}); "
            f"on a 3rd bounce for the same issue, resolve or escalate it yourself (see {ref('decisions.md', 'triage')})"
        )
    reason = missing.strip()
    if not reason:
        raise Refused("bounce needs --missing: what the owner must check, fix, or do itself")
    by_id = {item["id"]: item for item in state["work"]}
    gated = [entry["id"] for entry in row.get("blocks", [])
             if entry["phase"] == "landing" or by_id.get(entry["id"], {}).get("state") in {"ready", "shown"}]
    if gated and not hold and not unblock:
        raise Refused(
            f"{identity} gates landing or ready/shown work ({', '.join(gated)}); pass --hold to keep the gate closed "
            "until the owner re-asks with supersedes, or --unblock if the ask was non-blocking"
        )
    archive_decision_history(row, at, f"bounced: {reason}")
    row["status"] = "bounced"
    put(row, "applied", False, DECISION_KEYS)
    if hold:
        put(row, "hold", True, DECISION_KEYS)
    affected = ", ".join(entry["id"] for entry in row.get("blocks", [])) or "its owner"
    return f"{identity} bounced", [f"return {identity} to {affected} with what is missing ({reason}), then run applied"]


def escalate_decision(state, at, identity, reserved_class, why, meanwhile=None, recommendation=None,
                      weight=None, recommended=None, reversible_opts=None, irreversible_opts=None,
                      replacement_options=None):
    """Escalate an untriaged owner ask to the user's Inbox under a named reserved class or grant.user hold."""
    row = decision_row(state, identity)
    if row["status"] != "untriaged":
        raise Refused(f"{identity} is {row['status']}; only an untriaged ask can be escalated")
    reason = why.strip()
    if not reason:
        raise Refused("escalate needs --why: the reserved class reason or grant.user hold")
    if reserved_class == "grant-user" and not (state.get("grant", {}).get("user") or "").strip():
        raise Refused("--class grant-user requires grant.user in the program record; use a standard reserved class or record grant.user first")
    if replacement_options is not None:
        if any(effect is None for _, effect in replacement_options):
            raise Refused("each --option needs a following --effect")
        put(row, "options", [{"label": label, "effect": effect} for label, effect in replacement_options], DECISION_KEYS)
    options = row.get("options", [])
    if recommended is not None:
        if not 1 <= recommended <= len(options):
            raise Refused(f"{identity} has no option {recommended}")
        for idx, opt in enumerate(options, start=1):
            if idx == recommended:
                put(opt, "recommended", True, OPTION_KEYS)
            else:
                opt.pop("recommended", None)
    rev_set = set(reversible_opts or [])
    irrev_set = set(irreversible_opts or [])
    if rev_set & irrev_set:
        raise Refused("the same option cannot be both --reversible and --irreversible")
    for idx in sorted(rev_set | irrev_set):
        if not 1 <= idx <= len(options):
            raise Refused(f"{identity} has no option {idx}")
        put(options[idx - 1], "reversible", idx in rev_set, OPTION_KEYS)
    if meanwhile is not None:
        put(row, "meanwhile", meanwhile, DECISION_KEYS)
    if recommendation is not None:
        put(row, "recommendation", recommendation, DECISION_KEYS)
    if weight is not None:
        put(row, "weight", weight, DECISION_KEYS)
    row["status"] = "open"
    put(row, "escalation", {"class": reserved_class, "reason": reason}, DECISION_KEYS)
    return f"{identity} escalated ({reserved_class})", []


def withdraw_decision(state, at, identity, why, allow_bounced=False):
    """Withdraw a decision and preserve its history in rationale."""
    row = decision_row(state, identity)
    if row["status"] == "withdrawn" or (row["status"] == "bounced" and not allow_bounced and not row.get("hold")):
        raise Refused(f"{identity} is already {row['status']}")
    archive_decision_history(row, at, f"withdrawn: {why}")
    row["status"] = "withdrawn"
    row.pop("applied", None)
    row.pop("hold", None)
    return f"{identity} withdrawn", ["reconcile any blockers or work that depended on this decision"]


def next_approval_id(rows):
    numbers = [int(m[1]) for row in rows if (m := re.fullmatch(r"A(\d+)", row.get("id", "")))]
    return f"A{max(numbers, default=0) + 1}"


def add_program_approval(state, at, source, text_val, covers, picks, approval_id=None, expires=None):
    approvals = list(state.get("approvals", []))
    if approval_id is not None:
        identity = approval_id.strip()
        if not identity:
            raise Refused("approval ID must be a non-empty string")
    else:
        identity = next_approval_id(approvals)
    entry = {"id": identity, "date": at, "source": source, "text": text_val, "covers": covers, "picks": picks}
    if expires is not None:
        entry["expires"] = expires.strip()
    approvals.append(entry)
    put(state, "approvals", approvals, PROGRAM_KEYS)
    return entry


def revoke_program_approval(state, at, identity):
    approvals = copy.deepcopy(state.get("approvals", []))
    target = next((row for row in approvals if row["id"] == identity), None)
    if target is None:
        raise Refused(f"no approval {identity} in this program")
    if "revoked" in target:
        raise Refused(f"approval {identity} is already revoked")
    put(target, "revoked", at, APPROVAL_KEYS)
    put(state, "approvals", approvals, PROGRAM_KEYS)
    return f"revoke approval {identity}"


def move_coordinator(state, chief, takeover=False):
    """Transfer program ownership to a new coordinator thread and update live owner routes."""
    pending = [row["id"] for row in state.get("landings", []) if row["state"] in PENDING_LANDINGS]
    if pending:
        raise Refused(
            f"pending landing(s) {', '.join(pending)} are still active under the current coordinator; "
            f"withdraw each release and confirm forge cancellation (or record merged) before moving "
            f"(see {ref('landing.md', 'withdraw-a-release')})"
        )
    state["chief"] = chief
    updated = []
    for row in state["work"]:
        if row["state"] not in TERMINAL and "owner" in row:
            put(row["owner"], "route", ROUTES["top-level"], OWNER_KEYS)
            updated.append(row["id"])
    if takeover:
        notes = [
            "confirm the old thread is idle or gone and its heartbeat deleted; then from this thread run status, "
            f"force-publish, and set up this thread's heartbeat (see {ref('coordinator-move.md', 'after-either')})"
        ]
    else:
        notes = [
            f"do not publish from this thread; delete your heartbeat and send the handoff to the new coordinator "
            f"(see {ref('coordinator-move.md', 'move')})"
        ]
    if updated:
        notes.append(f"updated owner.route for {', '.join(updated)}")
    return f"move coordinator to {chief}", notes


def mutate_work(state, at, identity, add=False, title=None, repo=None, kind=None, work_state=None,
                unknown_reason=None, description=None, scope=None, finish_line=None, finish_line_reason=None,
                origin=None, blocked=None, clear_blocked=False, blocked_by=None, clear_blocked_by=False,
                sources=None, optional=False, required=False, prov_basis=None, prov_clears=None, prov_on=None,
                clear_provisional=False, scrap=False, rebase_onto=None, stack_on=None,
                decision_id=None, decision_option=None, answer_source=None):
    """Add, update, scrap, or rebase a work row, optionally answering its open decision in the same commit."""
    if scrap and rebase_onto is not None:
        raise Refused("choose either --scrap or --rebase-onto, not both")
    if stack_on is not None and rebase_onto is None:
        raise Refused("--stack-on requires --rebase-onto")
    if work_state == "scrapped":
        raise Refused("use --scrap (after withdrawing any pending landing) instead of --status scrapped")
    if work_state == "landed":
        raise Refused("record landed work through `record.py land --to landed` or `record.py status` after forge merge confirmation, not --status landed")
    existing = next((row for row in state["work"] if row["id"] == identity), None)
    notes = []
    if add:
        if existing is not None:
            raise Refused(f"work {identity} already exists; omit --add to update it")
        if not title or not repo:
            raise Refused("work --add needs --title and --repo")
        row = {"id": identity, "title": title, "repo": repo, "kind": kind or "outcome",
               "state": work_state or "planned", "checkedAt": at}
        state["work"].append(row)
        action = f"{identity} add: {title}"
    else:
        if existing is None:
            raise Refused(f"no work {identity}; pass --add to create it")
        row = existing
        if row["state"] == "landed":
            raise Refused(f"{identity} is already landed; create a follow-up outcome instead of mutating landed work")
        action = f"{identity} update"

    layers_by_id = {layer["id"]: (layer, owner_row) for owner_row in state["work"]
                    for layer in owner_row.get("layers", [])}
    effective_repo = repo if (repo is not None and not add) else row["repo"]
    if stack_on is not None:
        if stack_on not in layers_by_id:
            raise Refused(f"no layer {stack_on} to stack on")
        parent_layer, parent_row = layers_by_id[stack_on]
        if parent_row["repo"] != effective_repo:
            raise Refused(f"cannot stack {identity} ({effective_repo}) on {stack_on} in {parent_row['repo']}")
        if parent_layer["branch"] != rebase_onto:
            raise Refused(f"--rebase-onto {rebase_onto!r} does not match {stack_on}'s branch {parent_layer['branch']!r}")

    if decision_id is not None:
        target_decision = decision_row(state, decision_id)
        if target_decision["status"] != "open":
            raise Refused(f"{decision_id} is {target_decision['status']}; work --decision only answers an open decision")
        if not any(entry["id"] == identity for entry in target_decision.get("blocks", [])):
            raise Refused(f"{decision_id} does not block {identity}")
        if decision_option is None or not answer_source:
            raise Refused("work --decision needs --option <number> and --answer-source <msg>")
        chosen = option_label(target_decision, decision_option)
        _, answer_notes = settle(state, at, decision_id, chosen, "answered", source=answer_source)
        notes.extend(answer_notes)

    for key, value in (
        ("title", title if not add else None), ("repo", repo if not add else None),
        ("kind", kind if not add else None), ("description", description), ("scope", scope),
        ("finishLine", finish_line), ("finishLineReason", finish_line_reason), ("origin", origin),
        ("unknownReason", unknown_reason),
    ):
        if value is not None:
            put(row, key, value, WORK_KEYS)
    if work_state is not None and not add:
        row["state"] = work_state
        if work_state != "unknown":
            row.pop("unknownReason", None)
    if sources is not None:
        replace_list(row, "sources", sources)
    if clear_blocked:
        row.pop("blocked", None)
    elif blocked is not None:
        put(row, "blocked", blocked, WORK_KEYS)
    if clear_blocked_by:
        row.pop("blockedBy", None)
    elif blocked_by is not None:
        replace_list(row, "blockedBy", blocked_by)
    if optional:
        put(row, "required", False, WORK_KEYS)
    elif required:
        row.pop("required", None)

    if clear_provisional:
        row.pop("provisional", None)
    elif prov_basis is not None or prov_clears is not None or prov_on is not None:
        provisional = copy.deepcopy(row.get("provisional", {}))
        for key, value in (("basis", prov_basis), ("clears", prov_clears), ("on", prov_on)):
            if value is not None:
                put(provisional, key, value, ("basis", "clears", "on"))
        put(row, "provisional", provisional, WORK_KEYS)

    if scrap:
        if pending_landing(state, identity):
            raise Refused(f"{identity} has pending landing {pending_landing(state, identity)['id']}; withdraw it before scrapping")
        row["state"] = "scrapped"
        for key in ("blockedBy", "blocked", "unknownReason"):
            row.pop(key, None)
        action = f"{identity} scrapped"

    if rebase_onto is not None:
        if pending_landing(state, identity):
            raise Refused(f"{identity} has pending landing {pending_landing(state, identity)['id']}; withdraw it before rebasing")
        live_layers = [layer for layer in row.get("layers", []) if layer["status"] in LIVE_LAYERS]
        bottom_layers = [layer for layer in live_layers
                         if "stackedOn" not in layer or layers_by_id.get(layer["stackedOn"], (None, {}))[1].get("id") != identity]
        for layer in bottom_layers or live_layers[:1]:
            put(layer, "base", rebase_onto, LAYER_KEYS)
            if stack_on is not None:
                put(layer, "stackedOn", stack_on, LAYER_KEYS)
            else:
                layer.pop("stackedOn", None)
        if row["state"] == "ready":
            row["state"] = "in-review"
            row.pop("acceptance", None)
        for layer in live_layers:
            if layer["status"] == "ready":
                layer["status"] = "open" if layer.get("url") else "local"
        dead_ids = {item["id"] for item in state["work"] if dead_base(item)}
        unmerged_parent = (
            layers_by_id[stack_on][1]
            if (stack_on is not None and layers_by_id[stack_on][1]["id"] != identity
                and layers_by_id[stack_on][0]["status"] != "merged")
            else None
        )
        if unmerged_parent is not None:
            provisional = copy.deepcopy(row.get("provisional", {}))
            kept_on = [item for item in provisional.get("on", []) if item not in dead_ids and item != unmerged_parent["id"]]
            new_on = [*kept_on, unmerged_parent["id"]]
            put(provisional, "basis", prov_basis or f"Stacked on {unmerged_parent['id']} ({stack_on})", ("basis", "clears", "on"))
            put(provisional, "clears", prov_clears or (f"{', '.join(new_on)} land" if len(new_on) > 1 else f"{unmerged_parent['id']} lands"),
                ("basis", "clears", "on"))
            put(provisional, "on", new_on, ("basis", "clears", "on"))
            put(row, "provisional", provisional, WORK_KEYS)
        elif "provisional" in row and not clear_provisional:
            kept_on = [item for item in row["provisional"].get("on", []) if item not in dead_ids]
            if kept_on:
                row["provisional"]["on"] = kept_on
            elif "on" in row["provisional"] and prov_basis is None and prov_clears is None:
                row.pop("provisional", None)
            elif "on" in row["provisional"]:
                row["provisional"].pop("on", None)
        action = f"{identity} rebased onto {rebase_onto}"

    if not add and not any((
        title, repo, kind, work_state, unknown_reason, description, scope, finish_line, finish_line_reason,
        origin, blocked, clear_blocked, blocked_by, clear_blocked_by, sources, optional, required,
        prov_basis, prov_clears, prov_on, clear_provisional, scrap, rebase_onto, decision_id,
    )):
        raise Refused("work needs at least one field to update, or --add to create a row")
    row["checkedAt"] = at
    return action, notes


# Events. Each takes the committed program and returns the commit message and notes to print.

def start(state, at, work, owner, mode="top-level", session=None, route=None, workspace=None, replace=False):
    row = work_row(state, work)
    if row["state"] in TERMINAL:
        raise Refused(f"{work} is {row['state']}")
    recorded = row.get("owner", {})
    if recorded and recorded["name"] != owner and not replace:
        raise Refused(f"{work} already has owner {recorded['name']}; reconcile it, then pass --replace")
    if recorded and row["state"] in ACTIVE and not replace:
        raise Refused(f"{work} is already {row['state']} under {owner}")
    waiting = unsatisfied(state, row)
    if waiting:
        raise Refused(f"{work} is blocked by {', '.join(waiting)}; start it when they land, or record a provisional base")
    held = blocking_decisions(state, work, HALTING)
    if held:
        raise Refused(f"{work} is held by decision {', '.join(held)}")
    notes = []
    if "blockedBy" in row:
        notes.append(f"dropped satisfied blockedBy {', '.join(row.pop('blockedBy'))}")
    record = {} if replace else copy.deepcopy(recorded)
    record["name"] = owner
    if session:
        record.pop("seen", None)
    for key, value in (("session", session), ("start", mode), ("route", route or ROUTES[mode]), ("workspace", workspace)):
        if value:
            put(record, key, value, OWNER_KEYS)
    put(row, "owner", record, WORK_KEYS)
    if row["state"] in {"planned", "unknown"}:
        row["state"] = "building"
        row.pop("unknownReason", None)
    row["checkedAt"] = at
    return f"{work} start: {owner}", notes


def read_report(state_file, work):
    path = state_file.parent / "reports" / f"{work}.md"
    try:
        content = path.read_text()
    except OSError as error:
        raise Refused(f"cannot read {path}: {error.strerror}") from None
    match = REPORT_BLOCK.match(content)
    if not match:
        raise Refused(f"{path} must start with a ```json block; see {ref('program-state.md', 'owner-reports')}")
    try:
        block = json.loads(match[1])
    except json.JSONDecodeError as error:
        raise Refused(f"{path}: the report block is not JSON: {error}") from None
    if not isinstance(block, dict):
        raise Refused(f"{path}: the report block must be an object")
    return block, path


def objects(value, path):
    return records(value, f"report {path}")


def only(item, keys, path):
    known_keys(item, f"report {path}", keys)


def adopt_picture(value, path, files):
    """The files/ name of a copy of the picture at an absolute path; files gains its record path and content."""
    source = Path(value) if isinstance(value, str) else Path()
    if not source.is_absolute() or source.suffix.lower() not in IMAGE_SUFFIXES:
        raise Refused(f"{path} must be an absolute path to a {', '.join(IMAGE_SUFFIXES)} file")
    try:
        content = source.read_bytes()
    except OSError as error:
        raise Refused(f"cannot read {source}: {error.strerror}") from None
    name = content_name(content, source.suffix)
    files[name] = content
    return name


def shown_pictures(block, files):
    """Point each shown picture at a copy in the program's files folder, named by its content."""
    for index, item in enumerate(block.get("shown") or []):
        if isinstance(item, dict) and "image" in item:
            item["image"] = adopt_picture(item["image"], f"report shown[{index}].image", files)


def ask_pictures(ask, number, files):
    """Point each picture of a new ask, its own and its options', at a copy in the program's files folder."""
    pictures = ask.get("pictures")
    images = pictures.get("images") if isinstance(pictures, dict) else None
    for index, item in enumerate(images if isinstance(images, list) else []):
        if isinstance(item, dict) and "image" in item:
            item["image"] = adopt_picture(item["image"], f"report asks[{number}].pictures.images[{index}].image", files)
    for index, option in enumerate(ask.get("options") if isinstance(ask.get("options"), list) else []):
        if isinstance(option, dict) and "image" in option:
            option["image"] = adopt_picture(option["image"], f"report asks[{number}].options[{index}].image", files)


def ingest_followups(state, at, work, block, source, notes):
    """Record or update structured owner followups as discoveries; return (followed_ids, to_route, to_reply)."""
    followed, to_route, to_reply = [], [], []
    discoveries = list(state.get("discoveries", []))
    existing_by_id = {entry["id"]: entry for entry in discoveries if entry.get("id")}
    for index, entry in enumerate(objects(block.get("followups", []), "followups")):
        only(entry, FOLLOWUP_KEYS, f"followups[{index}]")
        fields(entry, f"followups[{index}]", ("id", "text"), ("evidence", "impact", "thread"))
        if "impact" in entry and entry["impact"] not in DISCOVERY_IMPACTS:
            raise Refused(f"followups[{index}].impact must be one of {', '.join(DISCOVERY_IMPACTS)}")
        existing_entry = existing_by_id.get(entry["id"])
        if existing_entry is not None:
            if existing_entry.get("work") != work or existing_entry.get("text") != entry["text"]:
                raise Refused(
                    f"followup ID {entry['id']!r} already belongs to another discovery "
                    f"({existing_entry.get('work') or existing_entry.get('origin')}); prefix owner followup IDs with {work}-"
                )
            changed = []
            for key in ("impact", "evidence", "thread"):
                if key in entry and entry[key] != existing_entry.get(key):
                    put(existing_entry, key, entry[key], DISCOVERY_KEYS)
                    changed.append(key)
            if "thread" in entry and existing_entry.get("reply") is None:
                put(existing_entry, "reply", "pending", DISCOVERY_KEYS)
                changed.append("reply")
            if not changed:
                notes.append(f"followup {entry['id']} is already recorded; left as it is")
                continue
            if "thread" in changed:
                put(existing_entry, "reply", "pending", DISCOVERY_KEYS)
            if "impact" in changed and existing_entry.get("status") == "routed":
                prior = existing_entry["route"]
                existing_entry["route"] = "pending"
                put(existing_entry, "status", "open", DISCOVERY_KEYS)
                if existing_entry.get("thread"):
                    put(existing_entry, "reply", "pending", DISCOVERY_KEYS)
                notes.append(f"followup {entry['id']} impact changed ({existing_entry['impact']}); reopened from {prior!r} for re-routing")
            if decision := awaiting_decision(state, entry["id"]):
                notes.append(f"followup {entry['id']} awaits Inbox decision {decision}")
            elif existing_entry.get("status") == "routed" and existing_entry.get("reply") == "pending":
                notes.append(
                    f"followup {entry['id']} attached thread {existing_entry['thread']} to routed home "
                    f"({existing_entry['route']}); send it to {work} and run `discovery --id {entry['id']} --reply-sent`"
                )
                to_reply.append(entry["id"])
            else:
                notes.append(f"followup {entry['id']} updated ({', '.join(changed)})")
                if existing_entry.get("status") == "open":
                    to_route.append(entry["id"])
            followed.append(entry["id"])
            continue
        item_row = {
            "id": entry["id"], "date": at, "origin": f"{work} report ({source})",
            "work": work, "text": entry["text"], "route": "pending", "status": "open",
        }
        for key in ("impact", "evidence", "thread"):
            if key in entry:
                item_row[key] = entry[key]
        if "thread" in entry:
            item_row["reply"] = "pending"
        ordered = {key: item_row[key] for key in DISCOVERY_KEYS if key in item_row}
        existing_by_id[entry["id"]] = ordered
        discoveries.append(ordered)
        followed.append(entry["id"])
        to_route.append(entry["id"])
    if followed:
        replace_list(state, "discoveries", discoveries, PROGRAM_KEYS)
    return followed, to_route, to_reply


def report(state, at, work, block, source, files):
    """Apply an owner report block: each field it names replaces that part of the record.

    files gains each picture the report adopts: its record path and content, for the commit that records it.
    """
    only(block, REPORT_KEYS, "block")
    row = work_row(state, work)
    if block.get("outcome") != work:
        raise Refused(f"the report block names outcome {block.get('outcome')!r}, not {work}")
    if block.get("state") not in STATES:
        raise Refused(f"report state must be one of {', '.join(STATES)}")
    if block["state"] in TERMINAL:
        raise Refused(f"a report cannot record {block['state']}: run status, which reads merges at the forge, "
                      "or record a scrap by hand")
    if row["state"] in TERMINAL:
        finished = f"{work} is already {row['state']}"
        if not block.get("followups"):
            raise Refused(f"{finished}; create a follow-up outcome instead of overwriting finished work")
        notes = [f"{finished}; kept state and layers intact and ingested delayed followups only"]
        if block.get("asks"):
            notes.append(f"ignored asks on {work}; create a follow-up outcome if new work needs a decision")
        followed, to_route, _ = ingest_followups(state, at, work, block, source, notes)
        if to_route:
            notes.append(f"route {', '.join(to_route)} with `discovery --id <ID> --route ...`")
        label = f", followups {', '.join(followed)}" if followed else " (followups already recorded)"
        return f"{work} delayed report{label}", notes
    merged = {layer["id"]: layer for layer in row.get("layers", []) if layer["status"] == "merged"}
    if "layers" in block:
        reported = {layer.get("id"): layer for layer in objects(block["layers"], "layers")}
        for identity, layer in reported.items():
            if layer.get("status") == "merged" and identity not in merged:
                raise Refused(f"report layer {identity} claims merged; report it ready and run status, "
                              "which reads merges at the forge")
        for identity, layer in merged.items():
            if reported.get(identity) != layer:
                raise Refused(f"report layer {identity} must repeat its merged record unchanged; the forge owns it")
    notes = []
    row["state"] = block["state"]
    if block["state"] != "unknown":
        row.pop("unknownReason", None)
    if "finishLine" in block:
        if "finishLine" not in row:
            put(row, "finishLine", block["finishLine"], WORK_KEYS)
        elif block["finishLine"] != row["finishLine"]:
            notes.append(f"the owner reports finish line {block['finishLine']}; the record keeps {row['finishLine']}")
    if "layers" in block:
        replace_list(row, "layers", objects(block["layers"], "layers"))
    if "proof" in block:
        proof = objects(block["proof"], "proof")
        for index, item in enumerate(proof):
            only(item, ("assertion", "verdict", "url"), f"proof[{index}]")
            if item.get("verdict") not in VERDICTS or not isinstance(item.get("assertion"), str):
                raise Refused(f"report proof[{index}] needs an assertion and a verdict: {', '.join(VERDICTS)}")
        replace_list(row, "evidence", [{"label": item["assertion"], "url": item["url"]} for item in proof if "url" in item])
        gaps = "; ".join(f"{item['verdict']}: {item['assertion']}" for item in proof if item["verdict"] != "pass")
        if gaps:
            put(row, "acceptance", gaps, WORK_KEYS)
        else:
            row.pop("acceptance", None)
    if "shown" in block:
        shown_pictures(block, files)
        replace_list(row, "results", objects(block["shown"], "shown"))
    if "blocked" in block:
        if block["blocked"] is None:
            row.pop("blocked", None)
        else:
            put(row, "blocked", block["blocked"], WORK_KEYS)
    if "waits" in block:
        reported = objects(block["waits"], "waits")
        for index, item in enumerate(reported):
            fields(known_keys(item, f"report waits[{index}]", ("on", "event")), f"report waits[{index}]", ("on", "event"))
        kept = {(wait["on"], wait["event"]) for wait in reported}
        waits = [wait for wait in state.get("waits", []) if wait.get("work") != work or (wait["on"], wait["event"]) in kept]
        have = {(wait["on"], wait["event"]) for wait in waits if wait.get("work") == work}
        waits += [{"date": at, "work": work, "on": wait["on"], "event": wait["event"]}
                  for wait in reported if (wait["on"], wait["event"]) not in have]
        replace_list(state, "waits", waits, PROGRAM_KEYS)
    asked = []
    for index, ask in enumerate(objects(block.get("asks", []), "asks")):
        only(ask, ASK_KEYS, f"asks[{index}]")
        existing = next((decision for decision in state["decisions"] if decision["id"] == ask.get("id")), None)
        if existing is not None:
            if existing["status"] == "bounced":
                raise Refused(
                    f"asks[{index}].id {ask.get('id')!r} was bounced; submit a new id with "
                    f"supersedes: {ask.get('id')!r} instead of reusing the bounced id"
                )
            notes.append(f"decision {ask.get('id')} is already recorded; left as it is")
            continue
        inherited_phase = None
        if "supersedes" in ask:
            prior_id = ask["supersedes"]
            prior = next((decision for decision in state["decisions"] if decision["id"] == prior_id), None)
            if prior is None or prior["status"] not in {"untriaged", "open", "bounced"}:
                raise Refused(f"asks[{index}].supersedes {prior_id!r} must name an untriaged, open, or bounced decision")
            if prior.get("reopened"):
                raise Refused(
                    f"asks[{index}].supersedes {prior_id!r} was reopened by the user; "
                    "reconcile reopened decisions with the coordinator instead of superseding them"
                )
            prior_blocks = prior.get("blocks", [])
            work_blocks = [entry for entry in prior_blocks if entry["id"] == work]
            other_blocks = [entry["id"] for entry in prior_blocks if entry["id"] != work]
            if prior.get("source") != source or not work_blocks:
                raise Refused(f"asks[{index}].supersedes {prior_id!r} can only revise an untriaged, open, or bounced ask from {source}")
            if other_blocks:
                raise Refused(
                    f"asks[{index}].supersedes {prior_id!r} also blocks {', '.join(other_blocks)}; "
                    "reconcile shared gates with coordinator withdraw"
                )
            inherited_phase = work_blocks[0]["phase"]
            withdraw_decision(state, at, prior_id, f"superseded by {ask.get('id')}", allow_bounced=True)
            notes.append(f"withdrew {prior_id} (superseded by {ask.get('id')})")
        ask_pictures(ask, index, files)
        decision = {"id": ask.get("id"), "question": ask.get("question"), "date": at, "source": source, "status": "untriaged"}
        decision |= {key: ask[key] for key in ("context", "pictures", "meanwhile", "recommendation", "options", "weight", "supersedes")
                     if key in ask}
        decision["blocks"] = [{"id": work, "phase": ask["phase"] if "phase" in ask else (inherited_phase or "acceptance")}]
        if "links" in ask:
            decision["links"] = ask["links"]
        state["decisions"].append({key: decision[key] for key in DECISION_KEYS if key in decision})
        asked.append(ask.get("id"))
    followed, to_route, _ = ingest_followups(state, at, work, block, source, notes)
    row["checkedAt"] = at
    message = f"{work} report: {block['state']}"
    if asked:
        message += f", asks {', '.join(asked)}"
        notes.append(
            f"triage {', '.join(asked)} before publishing: resolve routine reversible asks with `resolve`, "
            "bounce incomplete or self-serviceable asks with `bounce`, or escalate reserved-class asks with "
            f"`escalate --class <class> --why ...` (see {ref('decisions.md', 'triage')})"
        )
    if followed:
        message += f", followups {', '.join(followed)}"
        if to_route:
            notes.append(f"route {', '.join(to_route)} with `discovery --id <ID> --route ...`")
    return message, notes


def replace_list(row, key, value, order=WORK_KEYS):
    if value:
        put(row, key, value, order)
    else:
        row.pop(key, None)


def settle(state, at, identity, answer, status, source=None, basis=None):
    """Record an answer: answered when it is the user's, resolved when it is the coordinator's call."""
    row = decision_row(state, identity)
    if row["status"] in {"bounced", "withdrawn"}:
        raise Refused(f"{identity} was {row['status']}")
    if status == "resolved" and row["status"] not in {"untriaged", "open"}:
        raise Refused(f"{identity} is {row['status']}; only an untriaged or open decision can be resolved")
    if status == "answered" and row["status"] == "untriaged":
        raise Refused(f"{identity} is untriaged; triage it with resolve, bounce, or escalate before recording a user answer")
    if row["status"] not in {"untriaged", "open"}:
        earlier = f"{at}: replaced the earlier {row['status']} answer {json.dumps(row['answer'], ensure_ascii=False)}"
        earlier += f" (basis: {row.pop('basis')})." if "basis" in row else f" (source: {row.pop('answerSource')})."
        put(row, "rationale", f"{row['rationale']} {earlier}" if row.get("rationale") else earlier, DECISION_KEYS)
    row["status"] = status
    put(row, "answer", answer, DECISION_KEYS)
    if status == "answered":
        put(row, "answerSource", source, DECISION_KEYS)
    else:
        put(row, "basis", basis, DECISION_KEYS)
    put(row, "applied", False, DECISION_KEYS)
    affected = ", ".join(f"{entry['id']} ({entry['phase']})" for entry in row.get("blocks", []))
    return f"{identity} {status}", [f"update the owners of {affected or 'the work it affects'}, then run applied"]


def option_label(row, number):
    options = row.get("options", [])
    if not 1 <= number <= len(options):
        raise Refused(f"{row['id']} has no option {number}")
    return options[number - 1]["label"]


def pasted_choices(text, state=None):
    """(decision ID, revision, option number, label) for each choice in a pasted page prompt."""
    choices, pending = [], None
    for line in (line.strip() for line in text.splitlines()):
        decision = DECISION_LINE.match(line)
        if decision:
            pending = (json.loads(decision[1]), decision[2])
            choice = CHOICE_LINE.match(decision[3] or "")
            if choice:
                choices.append((*pending, int(choice[1]), json.loads(choice[2])))
                pending = None
            elif decision[3]:
                raise Refused(f"cannot read the choice in: {line}")
            continue
        choice = CHOICE_LINE.match(line)
        if choice and pending:
            choices.append((*pending, int(choice[1]), json.loads(choice[2])))
            pending = None
        elif line == "Reopen this decision." and pending:
            identity, digest = pending
            if state is not None:
                row = next((r for r in state["decisions"] if r["id"] == identity), None)
                if row is None or row["status"] not in {"resolved", "answered"} or revision(row) != digest:
                    raise Refused(f"{identity}: stale reopen prompt (revision {digest} does not match current settled revision); ask again")
            raise Refused(f"{identity}: verified reopen request (revision {digest}); run record.py reopen --decision {identity} --why \"...\"")
    if not choices:
        raise Refused("no decision choice found in the pasted text")
    return choices


def answer_pasted(state, at, text, source):
    """Record each pasted choice that matches its open decision's current revision; return the rest to ask again."""
    recorded, stale = [], []
    for identity, digest, number, label in pasted_choices(text, state):
        row = next((row for row in state["decisions"] if row["id"] == identity), None)
        options = row.get("options", []) if row else []
        if (row is None or row["status"] != "open" or revision(row) != digest
                or not 1 <= number <= len(options) or quoted(options[number - 1]["label"]) != quoted(label)):
            stale.append(identity)
            continue
        settle(state, at, identity, options[number - 1]["label"], "answered", source=source)
        recorded.append(identity)
    notes = [f"ask again: {identity} changed or closed since the page showed it" for identity in stale]
    if not recorded:
        raise Refused("; ".join(notes))
    affected = sorted({entry["id"] for identity in recorded for entry in decision_row(state, identity).get("blocks", [])})
    notes.append(f"update the owners of {', '.join(affected) or 'the work it affects'}, then run applied")
    return f"{', '.join(recorded)} answered", notes


def set_pictures(state, identity, images, option=None, shape=None):
    """Give an untriaged or open decision its pictures, or one option its picture; images are (files/ name, caption) pairs."""
    row = decision_row(state, identity)
    if row["status"] not in {"untriaged", "open"}:
        raise Refused(f"{identity} is {row['status']}; pictures go on untriaged or open decisions")
    if option is not None:
        if len(images) != 1 or images[0][1] or shape:
            raise Refused("an option takes one picture, captioned by the option's label, and no shape")
        options = row.get("options", [])
        if not 1 <= option <= len(options):
            raise Refused(f"{identity} has no option {option}")
        put(options[option - 1], "image", images[0][0], OPTION_KEYS)
        return f"{identity} picture for option {option}", []
    pictures = ({"shape": shape} if shape else {}) | {
        "images": [{"image": name} | ({"caption": caption} if caption else {}) for name, caption in images]}
    put(row, "pictures", pictures, DECISION_KEYS)
    return f"{identity} pictures: {shape or 'default shape'}, {len(images)} {'image' if len(images) == 1 else 'images'}", []


def applied(state, identities):
    """The coordinator passed these answers to the owners they affect."""
    for identity in identities:
        row = decision_row(state, identity)
        if row.pop("applied", None) is not False:
            raise Refused(f"{identity} has no answer waiting to be applied")
    return f"{', '.join(identities)} applied", []


def next_discovery_id(discoveries):
    numbers = [int(m[1]) for row in discoveries if (m := re.fullmatch(r"D(\d+)", row.get("id", "")))]
    return f"D{max(numbers, default=0) + 1}"


def record_discovery(state, at, identity=None, add=False, origin=None, work=None, text=None,
                     evidence=None, impact=None, route=None, reply_sent=False):
    """Add a discovery, record its disposition route, or mark a held deferred PR reply sent."""
    discoveries = list(state.get("discoveries", []))
    if work:
        work_row(state, work)
    if add:
        if not origin or not text:
            raise Refused("discovery --add needs --origin and --text")
        if identity and any(row.get("id") == identity for row in discoveries):
            raise Refused(f"discovery {identity} already exists")
        routed = bool(route and route.strip() and route.strip().lower() != "pending")
        assigned_id = identity or (None if routed else next_discovery_id(discoveries))
        entry = {
            "date": at, "origin": origin, "text": text,
            "route": route.strip() if routed else "pending",
            "status": "routed" if routed else "open",
        }
        if assigned_id:
            entry["id"] = assigned_id
        if work:
            entry["work"] = work
        if impact:
            entry["impact"] = impact
        if evidence:
            entry["evidence"] = evidence
        discoveries.append({key: entry[key] for key in DISCOVERY_KEYS if key in entry})
        replace_list(state, "discoveries", discoveries, PROGRAM_KEYS)
        label = assigned_id or origin
        return f"discovery {label}: {entry['route']}", []
    if decision := awaiting_decision(state, identity):
        raise Refused(f"discovery {identity} awaits Inbox decision {decision}")
    if reply_sent and not route:
        if not identity:
            raise Refused("discovery --reply-sent needs --id")
        target = next((row for row in discoveries if row.get("id") == identity), None)
        if target is None:
            raise Refused(f"no discovery {identity}")
        if target.get("status") != "routed":
            raise Refused(f"discovery {identity} must be routed before marking its deferred reply sent")
        if target.get("reply") != "pending":
            raise Refused(f"discovery {identity} has no pending deferred PR reply")
        put(target, "reply", "sent", DISCOVERY_KEYS)
        replace_list(state, "discoveries", discoveries, PROGRAM_KEYS)
        return f"discovery {identity} reply sent", []
    if not identity or not route or not route.strip():
        raise Refused("discovery needs --id and --route (or --reply-sent, or --add with --origin and --text)")
    target = next((row for row in discoveries if row.get("id") == identity), None)
    if target is None:
        raise Refused(f"no discovery {identity}")
    if target.get("status") == "routed":
        raise Refused(f"discovery {identity} is already routed ({target['route']})")
    if route.strip().lower() == "pending":
        raise Refused("routing a discovery needs a concrete destination, not 'pending'")
    target["route"] = route.strip()
    put(target, "status", "routed", DISCOVERY_KEYS)
    notes = []
    if target.get("thread"):
        put(target, "reply", "sent" if reply_sent else "pending", DISCOVERY_KEYS)
        if not reply_sent:
            notes.append(f"send recorded route ({target['route']}) to {target.get('work') or 'PR owner'} "
                         f"for thread {target['thread']}, then run `discovery --id {identity} --reply-sent`")
    replace_list(state, "discoveries", discoveries, PROGRAM_KEYS)
    return f"discovery {identity} routed: {target['route']}", notes


def wait(state, at, on, event=None, work=None, clear=False):
    if work:
        work_row(state, work)
    waits = state.get("waits", [])
    if clear:
        kept = [row for row in waits if not (row["on"] == on and row.get("work") == work)]
        if len(kept) == len(waits):
            raise Refused(f"no wait on {on!r}" + (f" for {work}" if work else ""))
        replace_list(state, "waits", kept, PROGRAM_KEYS)
        return f"wait cleared: {on}" + (f" ({work})" if work else ""), []
    if not event:
        raise Refused("a wait needs --event: what ends it")
    entry = {"date": at, "on": on, "event": event} | ({"work": work} if work else {})
    replace_list(state, "waits", [*waits, entry], PROGRAM_KEYS)
    return f"wait: {on}" + (f" ({work})" if work else ""), []


def release(state, at, works, lander=None, target=None, keep=None, note=None):
    """Release one merge set at the heads and bases the record holds."""
    rows = [work_row(state, identity) for identity in works]
    for row in rows:
        if row["state"] != "ready" or effective_finish(row) != "land":
            raise Refused(f"{row['id']} is not ready to land")
        held = blocking_decisions(state, row["id"])
        if held or unsatisfied(state, row) or row.get("blocked"):
            raise Refused(f"{row['id']} is held by {', '.join(held) or row.get('blocked') or 'its blockedBy'}")
        if pending_landing(state, row["id"]):
            raise Refused(f"{row['id']} already has pending landing {pending_landing(state, row['id'])['id']}")
    layers = [layer for row in rows for layer in row["layers"] if layer["status"] != "merged"]
    owners_of = {layer["id"]: (layer, row) for row in state["work"] for layer in row.get("layers", [])}
    unmerged = {layer["id"] for layer in layers}
    for layer in layers:
        below = owners_of.get(layer.get("stackedOn"))
        if below and below[0]["status"] != "merged" and below[0]["id"] not in unmerged:
            raise Refused(f"{layer['id']} stacks on unmerged {below[0]['id']} ({below[1]['id']}); release them together")
    for layer in layers:
        if not layer.get("head") or not layer.get("base"):
            raise Refused(f"layer {layer['id']} has no recorded head and base; run status first")
    owners = {row["owner"]["name"] for row in rows}
    lander = lander or (owners.pop() if len(owners) == 1 else None)
    if not lander:
        raise Refused("the set spans owners; name its one --lander")
    bottoms = {layer["base"] for layer in layers if layer.get("stackedOn") not in unmerged}
    target = target or (bottoms.pop() if len(bottoms) == 1 else None)
    if not target:
        raise Refused("name the --target branch")
    repos = {row["repo"] for row in rows}
    for landing in state.get("landings", []):
        if (landing["state"] in PENDING_LANDINGS and landing["target"] == target
                and repos & {work_row(state, identity)["repo"] for identity in landing["work"]}):
            raise Refused(f"landing {landing['id']} is still pending on {target}; one pending landing per target")
    numbers = [int(match[1]) for landing in state.get("landings", []) if (match := re.fullmatch(r"L(\d+)", landing["id"]))]
    identity = f"L{max(numbers, default=0) + 1}"
    entry = {"id": identity, "date": at, "chief": state["chief"], "lander": lander, "target": target, "work": works,
             "prs": [{"url": layer["url"], "head": layer["head"], "base": layer["base"]} for layer in layers],
             "state": "released"}
    entry |= {key: value for key, value in (("keep", keep), ("note", note)) if value}
    replace_list(state, "landings", [*state.get("landings", []), entry], PROGRAM_KEYS)
    return f"{identity} released: {', '.join(works)} to {target}", [
        f"resume {lander} with landing {identity} (see {ref('landing.md', 'name-one-lander')})"
    ]


def apply_forge_layer(layer, pr, work_id=None, notes=None):
    """Apply observed forge PR facts to one layer dict in place; return True if head or base moved."""
    moved = False
    for key, value in (("head", pr.get("headRefOid", "")), ("base", pr.get("baseRefName", ""))):
        recorded = layer.get(key, "")
        if value and not (recorded and (value.startswith(recorded) if key == "head" else value == recorded)):
            put(layer, key, value, LAYER_KEYS)
            moved = True
            if recorded and notes is not None and work_id is not None:
                notes.append(f"{work_id}: {layer['id']} {key} moved to {value[:7] if key == 'head' else value}")
    status = {"MERGED": "merged", "CLOSED": "closed"}.get(pr.get("state"))
    status = status or ("draft" if pr.get("isDraft") else "ready" if layer["status"] == "ready" and not moved else "open")
    if status != layer["status"]:
        if status == "closed" and notes is not None and work_id is not None:
            notes.append(f"{work_id}: {layer['id']} closed without merge")
        layer["status"] = status
    return moved


def move_landing(state, at, identity, to, read_pr, note=None):
    landing = next((row for row in state.get("landings", []) if row["id"] == identity), None)
    if landing is None:
        raise Refused(f"no landing {identity}")
    if landing["state"] in {"landed", "withdrawn"}:
        raise Refused(f"{identity} is already {landing['state']}")
    if landing["state"] == "cancelling" and to == "submitted":
        raise Refused(f"{identity} is cancelling; confirm stopped (--to withdrawn) or merged (--to landed)")
    if to in {"withdrawn", "cancelling"} and not note:
        raise Refused(f"moving a landing to {to} needs --note: why")
    if to == "withdrawn" and landing["state"] != "cancelling":
        raise Refused(
            f"{identity} is {landing['state']}; move it to --to cancelling first to fence its lander, "
            f"then confirm forge state before withdrawing (see {ref('landing.md', 'withdraw-a-release')})"
        )
    notes = []
    if to == "withdrawn":
        merged_urls, stopped_urls, observed = [], [], {}
        for pr in landing["prs"]:
            url = pr["url"]
            forge_pr = read_pr(url)
            if not isinstance(forge_pr, dict) or forge_pr.get("state") not in {"OPEN", "CLOSED", "MERGED"}:
                raise Refused(f"{url} returned incomplete forge state; confirm on GitHub before withdrawing")
            observed[url] = forge_pr
            if forge_pr["state"] == "MERGED":
                merged_urls.append(url)
                continue
            if "autoMergeRequest" not in forge_pr or not isinstance(forge_pr.get("isInMergeQueue"), bool):
                raise Refused(
                    f"{url} is missing definite auto-merge or merge-queue facts; confirm on GitHub before withdrawing"
                )
            if forge_pr["autoMergeRequest"] is not None or forge_pr["isInMergeQueue"]:
                raise Refused(f"{url} still has auto-merge or merge-queue armed on the forge; cancel it first")
            stopped_urls.append(url)
        if not stopped_urls:
            raise Refused(f"all PRs in {identity} already merged on the forge; record --to landed instead")
        landing["state"] = to
        if note:
            put(landing, "note", note, ("id", "date", "chief", "lander", "target", "work", "prs", "state", "keep", "note"))
        candidates = {}
        for wid in landing["work"]:
            index = next(i for i, item in enumerate(state["work"]) if item["id"] == wid)
            original = state["work"][index]
            updated = copy.deepcopy(original)
            for layer in updated.get("layers", []):
                forge_pr = observed.get(layer.get("url"))
                if not forge_pr:
                    continue
                if forge_pr["state"] == "MERGED":
                    apply_forge_layer(layer, forge_pr, wid, notes)
                else:
                    moved = False
                    head = forge_pr.get("headRefOid", "")
                    if head and not (layer.get("head") and head.startswith(layer["head"])):
                        put(layer, "head", head, LAYER_KEYS)
                        moved = True
                        notes.append(f"{wid}: {layer['id']} head moved to {head[:7]}")
                    base = forge_pr.get("baseRefName", "")
                    if base and layer.get("base") and base != layer["base"]:
                        moved = True
                        notes.append(f"{wid}: {layer['id']} base moved to {base}")
                    status = "closed" if forge_pr["state"] == "CLOSED" else (
                        "draft" if forge_pr.get("isDraft") else ("ready" if layer["status"] == "ready" and not moved else "open")
                    )
                    if status != layer["status"]:
                        if status == "closed":
                            notes.append(f"{wid}: {layer['id']} closed without merge")
                        layer["status"] = status
            if (updated["state"] == "ready"
                    and any(layer["status"] not in READY_LAYERS[effective_finish(updated)][0] for layer in updated.get("layers", []))):
                updated["state"] = "in-review"
                updated.pop("acceptance", None)
            if (merged_urls and updated.get("layers") and all(layer["status"] == "merged" for layer in updated["layers"])
                    and effective_finish(updated) == "land" and not blocking_decisions(state, wid)
                    and not updated.get("blocked") and not updated.get("blockedBy")):
                updated["state"] = "landed"
                updated.pop("unknownReason", None)
            updated["checkedAt"] = at
            fallback = lapsed(original, updated)
            fallback.pop("acceptance", None) if fallback["state"] != "ready" else None
            fallback["checkedAt"] = at
            options = [updated]
            if fallback != updated:
                options.append(fallback)
            if original not in options:
                options.append(original)
            candidates[index] = options
        for index, reason in first_valid(state, candidates).items():
            notes.append(f"{state['work'][index]['id']}: withdrew landing with partial forge state; settle by hand: {reason}")
        if merged_urls:
            notes.append(
                f"{identity} partially merged before cancellation: merged {', '.join(merged_urls)}; "
                f"confirmed stopped {', '.join(stopped_urls)} (fresh release required for remaining work)"
            )
        return f"{identity} {to}", notes
    if to == "landed":
        observed = {}
        for pr in landing["prs"]:
            forge_pr = read_pr(pr["url"])
            if not isinstance(forge_pr, dict) or forge_pr.get("state") != "MERGED":
                raise Refused(f"{pr['url']} is not merged on the forge")
            observed[pr["url"]] = forge_pr
        for wid in landing["work"]:
            row = work_row(state, wid)
            if effective_finish(row) != "land":
                raise Refused(f"{wid} has finish line {effective_finish(row)}, not land; reconcile it before recording {identity} landed")
            for layer in row.get("layers", []):
                if layer.get("url") in observed:
                    apply_forge_layer(layer, observed[layer["url"]], wid, notes)
            if all(layer["status"] == "merged" for layer in row.get("layers", [])):
                row["state"] = "landed"
                row.pop("unknownReason", None)
            row["checkedAt"] = at
    landing["state"] = to
    if note:
        put(landing, "note", note, ("id", "date", "chief", "lander", "target", "work", "prs", "state", "keep", "note"))
    if to == "cancelling":
        notes.append(
            f"notify {landing['lander']}, cancel any forge auto-merge or merge-queue entry, "
            f"then run --to withdrawn or --to landed (see {ref('landing.md', 'withdraw-a-release')})"
        )
    return f"{identity} {to}", notes


# Status: facts from the forge and the host.

PR_URL_RE = re.compile(r"^https?://([^/]+)/([^/]+)/([^/]+)/pull/(\d+)(?:[/?#].*)?$")
PR_GRAPHQL_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      state isDraft headRefOid baseRefName isInMergeQueue
      autoMergeRequest { enabledAt }
    }
  }
}
"""
GH_PR_VIEW_FIELDS = "url,state,isDraft,headRefOid,baseRefName,autoMergeRequest"


def gh_pr_graphql(gh, host, owner, name, number):
    cmd = [
        gh, "api", "graphql", "--hostname", host,
        "-f", f"query={PR_GRAPHQL_QUERY}",
        "-f", f"owner={owner}",
        "-f", f"name={name}",
        "-F", f"number={int(number)}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise OSError(result.stderr.strip() or f"gh exited with status {result.returncode}")
    payload = json.loads(result.stdout)
    if payload.get("errors"):
        messages = "; ".join(err.get("message", str(err)) for err in payload["errors"])
        raise OSError(f"GitHub GraphQL error: {messages}")
    pr = ((payload.get("data") or {}).get("repository") or {}).get("pullRequest")
    if not isinstance(pr, dict):
        raise OSError(f"pull request {owner}/{name}#{number} not found")
    return pr


def gh_pr(target):
    gh = shutil.which("gh")
    if not gh:
        raise OSError("gh is not installed")
    match = PR_URL_RE.match(target)
    if match:
        return gh_pr_graphql(gh, *match.groups())
    result = subprocess.run(
        [gh, "pr", "view", target, "--json", GH_PR_VIEW_FIELDS],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode:
        raise OSError(result.stderr.strip() or f"gh exited with status {result.returncode}")
    pr = json.loads(result.stdout)
    url_match = PR_URL_RE.match(pr.get("url", "")) if isinstance(pr, dict) else None
    if url_match:
        return gh_pr_graphql(gh, *url_match.groups())
    return pr


def t3_thread(identity):
    cli = os.environ.get("T3CODE_CLI_PATH") or shutil.which("t3")
    if not cli:
        raise OSError("no T3 CLI: T3CODE_CLI_PATH is unset and t3 is not on PATH")
    result = subprocess.run([cli, "thread", "show", "--json", "--messages", "1", identity],
                            capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise OSError(result.stderr.strip() or f"t3 exited with status {result.returncode}")
    return json.loads(result.stdout)["thread"]


def thread_id(session):
    parts = urlsplit(session)
    segments = [segment for segment in (parts.netloc if parts.scheme == "t3-thread" else "", *parts.path.split("/")) if segment]
    return unquote(segments[-1]) if segments else None


def chief_thread_id(chief):
    """Extract the coordinator's own T3 thread ID from a thread URL, Markdown link, or angle-bracket link."""
    if not isinstance(chief, str):
        return None
    match = THREAD_URL_RE.search(chief)
    return thread_id(match.group(0)) if match else None


def normalize_chief_id(value):
    """Normalize a --chief-id link or bare thread ID (preserving colon prefixes like mcp:launch:...)."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return chief_thread_id(stripped) or stripped


def chief_matches(caller, committed_chief):
    """True when caller thread ID matches committed_chief (handling raw T3CODE_THREAD_ID and single-encoded IDs)."""
    return bool(caller and committed_chief) and (caller == committed_chief or unquote(caller) == committed_chief)


def caller_chief_id(explicit=None):
    """Resolve calling thread ID: ambient T3CODE_THREAD_ID wins; refuse when --chief-id conflicts."""
    env_id = os.environ.get("T3CODE_THREAD_ID", "").strip() or None
    arg_id = normalize_chief_id(explicit) if explicit else None
    if env_id and arg_id and not (chief_matches(env_id, arg_id) or chief_matches(arg_id, env_id)):
        raise Refused(f"--chief-id ({arg_id}) does not match this thread's T3CODE_THREAD_ID ({env_id})")
    return env_id or arg_id


def chief_mismatch(state, chief_id_arg=None):
    """Verify caller identity against committed chief; warn if chief is not a link, return (caller, expected) on mismatch."""
    caller = caller_chief_id(chief_id_arg)
    if not caller:
        return None
    committed_chief = chief_thread_id(state.get("chief"))
    if not committed_chief:
        print(
            f"warning: chief is not a thread link ({state.get('chief', '')!r}); "
            "record a T3 thread link via `record.py move --chief <this thread link> --takeover`",
            file=sys.stderr,
        )
        return None
    return None if chief_matches(caller, committed_chief) else (caller, committed_chief)


def check_chief_ownership(state, chief_id_arg=None, takeover=False):
    """Refuse when caller identity is known, chief is a thread link, and they differ (unless takeover)."""
    if takeover:
        caller_chief_id(chief_id_arg)
        return
    if mismatch := chief_mismatch(state, chief_id_arg):
        caller, expected = mismatch
        raise Refused(
            f"this thread ({caller}) is not the program's coordinator (chief is {expected}); "
            f"forward actionable items to chief under {ref('coordinator-move.md', 'check-the-coordinator')} "
            "(or pass --takeover on move/land after explicit user takeover approval)"
        )


def check_chief_thread(state, read_thread):
    """Return a size warning when the coordinator's own thread is large or times out."""
    identity = chief_thread_id(state.get("chief"))
    if not identity:
        return None
    try:
        thread = read_thread(identity)
    except subprocess.TimeoutExpired:
        return (
            "chief: coordinator thread timed out while reading; keep this thread and read the committed record "
            f"(see {ref('lifecycle.md', 'heartbeat')})"
        )
    except (OSError, ValueError, KeyError):
        return None
    if not isinstance(thread, dict):
        return None
    runs, items = thread.get("runCount"), thread.get("itemCount")
    runs = runs if type(runs) is int else None
    items = items if type(items) is int else None
    if (runs is not None and runs >= CHIEF_MAX_RUNS) or (items is not None and items >= CHIEF_MAX_ITEMS):
        parts = ([f"{runs} runs"] if runs is not None else []) + ([f"{items} items"] if items is not None else [])
        return (f"chief: coordinator thread is large ({', '.join(parts)}; "
                f"threshold {CHIEF_MAX_RUNS} runs / {CHIEF_MAX_ITEMS} items); keep this thread and read the committed record "
                f"(see {ref('lifecycle.md', 'heartbeat')})")
    return None


def read_owners(state, read_thread):
    """Thread facts per open work row with an owner session: {work ID: thread or error string}."""
    found, cache = {}, {}
    for row in state["work"]:
        session = row.get("owner", {}).get("session")
        if row["state"] in TERMINAL or not session:
            continue
        identity = thread_id(session)
        if identity not in cache:
            try:
                cache[identity] = read_thread(identity)
            except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
                cache[identity] = f"could not read its thread: {error}"
        found[row["id"]] = cache[identity]
    return found


def read_layers(row, read_pr, forge, notes):
    """Apply forge facts to a copy of the row's layers; return it and whether every read succeeded."""
    facts, reads, failed = copy.deepcopy(row), 0, 0
    for layer in facts.get("layers", []):
        if "url" not in layer or layer["status"] == "merged":
            continue
        reads += 1
        try:
            pr = forge[layer["url"]] = read_pr(layer["url"])
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            failed += 1
            notes.append(f"{row['id']}: could not read {layer['url']}: {error}")
            continue
        apply_forge_layer(layer, pr, row["id"], notes)
    return facts, reads, failed


def lapsed(row, facts):
    """The recorded row, with readiness withdrawn from each layer whose observed facts no longer support it."""
    unready = copy.deepcopy(row)
    observed = {layer["id"]: layer for layer in facts.get("layers", [])}
    allowed = READY_LAYERS.get(effective_finish(row), (set(),))[0]
    unsupported = [layer for layer in unready.get("layers", []) if observed[layer["id"]]["status"] not in allowed]
    for layer in unsupported:
        if layer["status"] == "ready":
            layer["status"] = "open"
    if unready["state"] == "ready" and unsupported:
        unready["state"] = "in-review"
    return unready


def derived_state(row):
    """The state the row's layers now imply, or its current one."""
    layers = row.get("layers", [])
    if layers and all(layer["status"] == "merged" for layer in layers) and effective_finish(row) == "land":
        return "landed"
    if row["state"] == "ready" and any(layer["status"] not in READY_LAYERS[effective_finish(row)][0] for layer in layers):
        return "in-review"
    return row["state"]


def first_valid(state, candidates):
    """Raise each row from its original toward its best candidate while the whole program stays valid.

    Rows go in ID order and passes repeat until none moves, so a row stays back only when its own
    change fails against everything else that was accepted. Return why each row stayed back.
    """
    levels = {index: len(options) - 1 for index, options in candidates.items()}
    reasons = {}

    def accepts(trial):
        for index, level in trial.items():
            state["work"][index] = candidates[index][level]
        try:
            validate(state)
            return None
        except ValueError as error:
            return error

    order = sorted(candidates, key=lambda index: candidates[index][-1]["id"])
    moved = True
    while moved:
        moved = False
        for index in order:
            for level in range(levels[index]):
                problem = accepts(levels | {index: level})
                if problem is None:
                    levels[index], moved = level, True
                    reasons.pop(index, None)
                    break
                if level == 0:
                    reasons[index] = problem
    accepts(levels)
    return {index: reasons[index] for index in candidates if levels[index] > 0}


def seen_moved(row, thread, at):
    """Whether a thread read tells something other than the owner state the record holds, whenever each was read."""
    recorded = row["owner"].get("seen", {})
    return {key: value for key, value in observation(thread, at).items() if key != "at"} != {
        key: value for key, value in recorded.items() if key != "at"}


def refresh_due(stamp, at, stale_hours):
    """True when stamp is absent or at least half the stale window old."""
    return not stamp or (parse_time(at) - parse_time(stamp)).total_seconds() >= stale_hours * 1800


def observe(state, at, read_pr, threads, stale_hours=STALE_HOURS):
    """Apply forge facts and owner thread states to open work and pending landings; return notes on what changed or needs a hand."""
    notes, forge, candidates, kept, read_ok, originals = [], {}, {}, {}, {}, {}
    for index, row in enumerate(state["work"]):
        if row["state"] in TERMINAL:
            continue
        originals[index] = copy.deepcopy(row)
        facts, reads, failed = read_layers(row, read_pr, forge, notes)
        thread = threads.get(row["id"])
        if thread:
            reads += 1
            failed += isinstance(thread, str)
        read_ok[index] = bool(reads and not failed)
        derived = copy.deepcopy(facts) | {"state": derived_state(facts)}
        if derived["state"] != "unknown":
            derived.pop("unknownReason", None)
        if derived != row:
            labels = ((derived, None), (facts, "its forge facts"), (lapsed(row, facts), "that its readiness lapsed"),
                      (row, "nothing"))
            unique = [(option, label) for position, (option, label) in enumerate(labels)
                      if option is row or option not in [other for other, _ in labels[position + 1:]]]
            candidates[index] = [option for option, _ in unique]
            kept[index] = {id(option): label for option, label in unique}
    reasons = first_valid(state, candidates)
    for index, (*_, original) in candidates.items():
        row = state["work"][index]
        if index in reasons:
            notes.append(f"{row['id']}: recorded {kept[index][id(row)]} from the forge; settle by hand: {reasons[index]}")
        elif row["state"] != original["state"]:
            notes.append(f"{row['id']}: {original['state']} -> {row['state']}")
    for index, original in originals.items():
        row = state["work"][index]
        has_thread = row["id"] in threads
        thread = threads.get(row["id"])
        thread_moved = has_thread and seen_moved(row, thread, at)
        seen_due = isinstance(thread, dict) and refresh_due(row["owner"].get("seen", {}).get("at"), at, stale_hours)
        if read_ok[index] and (row != original or thread_moved or refresh_due(row.get("checkedAt"), at, stale_hours) or seen_due):
            row["checkedAt"] = at
        if has_thread and (thread_moved or (isinstance(thread, dict) and (row.get("checkedAt") == at or seen_due))):
            put(row["owner"], "seen", observation(thread, at), OWNER_KEYS)
    merged = {layer["url"] for row in state["work"] for layer in row.get("layers", [])
              if layer["status"] == "merged" and "url" in layer}
    for landing in state.get("landings", []):
        if landing["state"] not in PENDING_LANDINGS:
            continue
        all_merged = all(entry["url"] in merged or forge.get(entry["url"], {}).get("state") == "MERGED" for entry in landing["prs"])
        if all_merged and all(work_row(state, wid)["state"] == "landed" for wid in landing["work"]):
            landing["state"] = "landed"
            notes.append(f"{landing['id']}: landed")
            continue
        for entry in landing["prs"]:
            pr = forge.get(entry["url"])
            if pr and pr.get("state") != "MERGED" and (
                    not pr.get("headRefOid", "").startswith(entry["head"])
                    or (not re.fullmatch(r"[0-9a-f]{7,40}", entry["base"]) and pr.get("baseRefName") != entry["base"])):
                notes.append(
                    f"{landing['id']}: a released head or base moved; move it to --to cancelling before notifying "
                    f"{landing['lander']} and confirm forge cancellation before withdrawing "
                    f"(see {ref('landing.md', 'withdraw-a-release')})"
                )
                break
    return notes



VERDICT_EXIT = {"done": 0, "waiting": 3, "working": 4, "runnable": 5}
QUIET = {"waiting", "working"}  # a heartbeat stays quiet on these while the digest holds



def waiting_line(assessment):
    """The one line a waiting coordinator ends its turn with."""
    parts = [(f"Inbox {entry['id']}" if entry["kind"] == "need" else f"{entry['id']}: {entry['text']}")
             + (f" ({entry['age']})" if "age" in entry else "") for entry in assessment["waiting"]]
    return f"Waiting on {'; '.join(parts)}. Nothing is runnable."


def waiting_cadence_hint(assessment, state=None):
    """Suggest pausing or adjusting the heartbeat when 0 owners are running."""
    kinds = {entry["kind"] for entry in assessment["waiting"]}
    has_external_pr_dep = bool(state) and any(
        row["state"] == "ready" and effective_finish(row) != "land"
        and any(row["id"] in other.get("blockedBy", []) for other in state["work"] if other["state"] not in TERMINAL)
        for row in state["work"]
    )
    lifecycle_ref = ref("lifecycle.md", "heartbeat")
    if "need" in kinds and kinds <= {"need", "dependency"} and not has_external_pr_dep:
        return f"0 owners running (waiting purely on open Inbox); pause the heartbeat (enabled: false) under {lifecycle_ref}"
    return f"0 owners running; adjust heartbeat cadence to the expected event under {lifecycle_ref} (1-6h for slow external waits)"


ITEM_REFS = {
    "triage ask": ("decisions.md", "triage"),
    "provisional start": ("dependencies.md", "coordinating-provisional-work"),
    "release": ("landing.md", "when-an-outcome-may-land"),
    "apply answer": ("decisions.md", "record-an-answer"),
    "inbox cap": ("decisions.md", "inbox-items"),
    "buried blocker": ("decisions.md", "inbox-items"),
}


def heartbeat_resume_cue(state, prev_running, cur_running):
    """Return a re-enable cue when running owners go from 0 to >0 while a heartbeat is configured or paused."""
    hb = (state.get("grant", {}).get("heartbeat") or "").strip()
    if not hb or automation_cleared(hb) or cur_running <= 0 or prev_running != 0:
        return None
    return (
        f"heartbeat: running owners resumed ({cur_running}); if the heartbeat ({hb}) is paused, "
        f"re-enable it (enabled: true) and verify nextRunAt (see {ref('lifecycle.md', 'heartbeat')})"
    )


def show(assessment, state=None, *, bound=False):
    print(f"verdict: {assessment['verdict']} (digest {assessment['digest']})")
    for group in ("runnable", "working", "waiting", "attention"):
        for entry in assessment[group]:
            since = f" ({entry['age']})" if "age" in entry else ""
            target = ITEM_REFS.get(entry["kind"])
            pointer = f" [see {ref(*target)}]" if target else ""
            print(f"{entry['kind']}: {entry['id']}: {entry['text']}{since}{pointer}")
    if assessment["verdict"] == "waiting":
        print(f"say: {waiting_line(assessment)}")
        if bound:
            print("hint: Keep Operations awake through confirmation. Pause only for a pure user wait after delivery.")
        else:
            print(f"hint: {waiting_cadence_hint(assessment, state)}")


# Command line.

def programs_root(override=None):
    """Default root for coordinator program containers outside any project repo."""
    if override is not None:
        return Path(override).expanduser().absolute()
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return (base / "coordinator" / "programs").absolute()


def program_slug(value):
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:48].strip("-")
    if not slug:
        raise Refused("could not derive a folder slug; pass --slug with ASCII letters or digits")
    return slug


def default_state_path(title, slug=None, root=None):
    """Default program.json path: <programs root>/<YYYY-MM-DD>-<slug>/record/program.json."""
    day = now()[:10]
    return programs_root(root) / f"{day}-{program_slug(slug or title)}" / "record" / "program.json"


def git_dir_for(folder):
    """Return the resolved git directory containing folder (worktree, bare repo, or .git metadata), or None."""
    probe = folder.expanduser().resolve()
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    if not probe.exists():
        return None
    if probe.is_file():
        probe = probe.parent
    result = subprocess.run(
        ["git", "-C", str(probe), "rev-parse", "--absolute-git-dir"],
        capture_output=True, text=True, env=git_env(),
    )
    return Path(result.stdout.strip()).resolve() if result.returncode == 0 and result.stdout.strip() else None


def repo_status(folder):
    """Return git status --porcelain for a standalone git repo root, or None if folder is not one."""
    resolved = folder.resolve()
    if not (resolved / ".git").is_dir():
        return None
    env = git_env()
    top = subprocess.run(["git", "-C", str(resolved), "rev-parse", "--show-toplevel"], capture_output=True, text=True, env=env)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != resolved:
        return None
    status = subprocess.run(
        ["git", "-C", str(resolved), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True, text=True, env=env,
    )
    return status.stdout.strip() if status.returncode == 0 else None


def automation_cleared(value):
    """True when a grant automation field is explicitly recorded as None or None (<reason>)."""
    return bool(value) and bool(re.match(r"^none(?:\s*\([^)]*\S[^)]*\))?$", value.strip(), re.I))


def write_git_excludes(state_file):
    """Ignore untracked coordinator artifacts in record/.git/info/exclude."""
    git_dir = Path(git(state_file, "rev-parse", "--absolute-git-dir").strip())
    exclude = git_dir / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []
    additions = [entry for entry in ("reports/", "command-center.html", "command-center.next.html")
                 if entry not in existing]
    if additions:
        prefix = "\n" if existing and existing[-1] != "" else ""
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(prefix + "\n".join(additions) + "\n")


class Record:
    """One program folder: its state file in git, and the page rendered from HEAD."""

    def __init__(self, state_file, page=None):
        self.file = state_file.expanduser().absolute()
        self.page = (page or self.file.with_name("command-center.html")).expanduser().absolute()

    def git(self, *args):
        return git(self.file, *args)

    def dirty(self):
        return self.git("status", "--porcelain", "--", self.file.name).strip()

    def seen_file(self):
        """What the coordinator last saw. It lives in the git directory, so it never shows as a record change."""
        return Path(self.git("rev-parse", "--absolute-git-dir").strip()) / "coordinator-seen.json"

    def seen(self):
        """The digest, forge notes, and last observed running-owner count the coordinator saw."""
        try:
            data = json.loads(self.seen_file().read_text())
            if isinstance(data, dict):
                return {"digest": data.get("digest"), "notes": data.get("notes", []), "running": data.get("running"),
                        "snapshot": data.get("snapshot")}
        except (OSError, ValueError):
            pass
        return {"digest": None, "notes": [], "running": None}

    def remember(self, digest, notes=None, running=None, snapshot=None):
        """Record what was seen; notes and running default to prior values when omitted."""
        prior = self.seen()
        seen = {
            "snapshot": prior.get("snapshot") if snapshot is None else snapshot,
            "digest": digest,
            "notes": prior["notes"] if notes is None else notes,
            "running": prior["running"] if running is None else running,
        }
        self.seen_file().write_text(json.dumps(seen) + "\n")

    def track_running(self, state, cur_running):
        """Record running-owner count and return a resume cue on 0 -> >0 transitions."""
        prior = self.seen()
        cue = heartbeat_resume_cue(state, prior["running"], cur_running)
        self.remember(prior["digest"], running=cur_running)
        return cue

    def load(self):
        """The committed program. An uncommitted change stops the command with its diff."""
        self.git("ls-files", "--error-unmatch", "--", self.file.name)
        if self.dirty():
            raise Refused(f"{self.file} has an uncommitted change. Settle it with the user first: to keep it, check it "
                          f"with render_dashboard.py --check and commit it; otherwise run "
                          f"git -C {self.file.parent} checkout HEAD -- {self.file.name}\n"
                          + self.git("diff", "HEAD", "--", self.file.name))
        text = self.file.read_text()
        state = validate(json.loads(text))
        if text != layout(state):
            raise Refused(f"{self.file} is not one value per line; run render_dashboard.py --check for the fix")
        return state

    def create(self, state, message):
        """Initialize a new git-backed program record; a failure leaves no state file or staged entry."""
        if self.file.exists():
            raise Refused(f"{self.file} already exists")
        target = self.file.parent.resolve()
        hint = f"keep program records outside project repos and worktrees (omit --state to use {programs_root()})"
        if (enclosing := git_dir_for(target.parent)) is not None:
            raise Refused(f"{self.file.parent} is inside git repository {enclosing}; {hint}")
        git_entry = target / ".git"
        if git_entry.is_file():
            raise Refused(f"{self.file.parent} is a linked git worktree; {hint}")
        if not git_entry.exists() and target.exists() and (existing_git := git_dir_for(target)) is not None:
            raise Refused(f"{self.file.parent} is inside git repository {existing_git}; {hint}")
        validate(state)
        if git_entry.exists():
            tracked = [line for line in self.git("ls-files").splitlines() if line]
            if self.file.name in tracked:
                raise Refused(f"{self.file.name} is already tracked or staged in git")
            if tracked:
                raise Refused(f"{self.file.parent} is an existing git repository with tracked files; {hint}")
            if subprocess.run(["git", "-C", str(target), "rev-parse", "--verify", "-q", "HEAD"], capture_output=True, env=git_env()).returncode == 0:
                head_files = [line for line in self.git("ls-tree", "--name-only", "HEAD").splitlines() if line]
                if self.file.name in head_files:
                    raise Refused(f"{self.file.name} already exists in HEAD (staged deletion); settle it instead of running init")
                if head_files:
                    raise Refused(f"{self.file.parent} is an existing git repository with committed files; {hint}")
        self.file.parent.mkdir(parents=True, exist_ok=True)
        (self.file.parent / "reports").mkdir(exist_ok=True)
        if not git_entry.exists():
            self.git("init", "-q")
        write_git_excludes(self.file)
        created_file = staged = False
        try:
            with self.file.open("x", encoding="utf-8") as handle:
                created_file = True
                handle.write(layout(state))
            self.git("add", "--", self.file.name)
            staged = True
            self.git("commit", "-q", "-m", message, "--", self.file.name)
        except FileExistsError:
            raise Refused(f"{self.file} already exists") from None
        except (Refused, ValueError, OSError):
            if staged:
                with contextlib.suppress(ValueError):
                    self.git("rm", "-q", "-f", "--cached", "--ignore-unmatch", "--", self.file.name)
            if created_file:
                self.file.unlink(missing_ok=True)
            raise
        print(f"state: {self.file}")
        print(f"committed: {message}")

    def save(self, state, message, files=None):
        """Commit state with files (record path: content) written into the program folder; a failure changes nothing."""
        validate(state)
        files = files or {}
        previous = self.file.read_text()
        created, staged = [], False
        try:
            for name, content in files.items():
                if place(target := self.file.parent / name, content):
                    created.append(target)
            check_pictures(self.file.parent, state)
            self.file.write_text(layout(state))
            if files:
                staged = True
                self.git("add", "--", *files)
            self.git("commit", "-q", "-m", message, "--", self.file.name, *files)
        except (Refused, ValueError, OSError):
            self.file.write_text(previous)
            if staged:
                with contextlib.suppress(ValueError):
                    self.git("reset", "-q", "--", *files)
            for target in created:
                target.unlink(missing_ok=True)
            raise
        print(f"committed: {message}")

    def render(self):
        """Stage HEAD's page and return 'current', 'behind', or 'blocked'."""
        staged = self.page.with_name(f"{self.page.stem}.next{self.page.suffix}")
        try:
            import inbox
            state = committed(self.file)
            hosting = state.get("hosting", "").rstrip("/")
            if hosting.endswith(".ts.net:10443"):
                expected = programs_root() / self.file.parent.parent.name / "record/program.json"
                if self.file.resolve() != expected.resolve():
                    print(f"page: blocked. The private inbox scans {programs_root()}/*/record/program.json")
                    return "blocked"
                try:
                    target = inbox.destination()
                except (ValueError, OSError) as error:
                    print(f"page: blocked by private inbox configuration. {error}")
                    return "blocked"
                if hosting != target.url:
                    print("page: blocked. Private inbox address differs from the program hosting grant.")
                    return "blocked"
                validate(state)
                if pending := untriaged_decisions(state):
                    raise UntriagedAsks(pending)
                check_pictures(self.file.parent, state)
                print(f"page: private inbox source current at HEAD; verify sync separately at {target.url}")
                return "current"
            behind = stage_page(self.file, self.page)
            head = self.git("rev-parse", "--short", "HEAD").strip()
        except UntriagedAsks as error:
            print(
                f"page: blocked by untriaged ask(s) {', '.join(error.ids)}; "
                f"triage with resolve, bounce, or escalate before publishing (see {ref('decisions.md', 'triage')})."
            )
            return "blocked"
        except (OSError, ValueError) as error:
            print(f"page: render failed after the record was saved: {error}. Retry with render_dashboard.py --page.")
            return "behind"
        if behind:
            files = page_files(staged.read_text())
            beside = f" with {', '.join(files)} from beside it" if files else ""
            prep = SKILL_DIR / "scripts" / "prepare_sites.py"
            print(
                f"page: behind record {head}. Publish {staged}{beside}, then move it over {self.page} "
                f"(see {ref('hosting.md', 'render-and-publish')}; for Codex Sites run "
                f"`python3 {prep} --page {staged}` under {ref('hosting.md', 'prepare-sites-output')})."
            )
            return "behind"
        print(f"page: published page matches record {head}")
        return "current"


def paired_argument(lead, follow):
    """Build an argparse Action pairing repeatable lead flags with trailing companion flags in order."""

    class PairedArgument(argparse.Action):
        def __call__(self, parser, namespace, value, option_string=None):
            pairs = list(getattr(namespace, self.dest) or [])
            if option_string == lead:
                pairs.append([value, None])
            elif not pairs or pairs[-1][1] is not None:
                parser.error(f"{follow} follows the {lead} it describes")
            else:
                pairs[-1][1] = value
            setattr(namespace, self.dest, pairs)

    return PairedArgument


def arguments():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--page", type=Path, help="The last published page; default command-center.html beside the state")
    common.add_argument("--next", help="Also set the program's next action")
    shared = argparse.ArgumentParser(add_help=False, parents=[common])
    shared.add_argument("--state", required=True, type=Path, help="The program.json file")
    shared.add_argument("--chief-id", help="Calling coordinator thread ID/link when T3CODE_THREAD_ID is unset (must match T3CODE_THREAD_ID if both are set)")
    init_shared = argparse.ArgumentParser(add_help=False, parents=[common])
    init_shared.add_argument(
        "--state", type=Path,
        help="Override path to program.json; defaults to ${XDG_STATE_HOME:-~/.local/state}/coordinator/programs/<YYYY-MM-DD>-<slug>/record/program.json",
    )
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("init", parents=[init_shared], help="Create and commit a new program record")
    command.add_argument("--title", required=True)
    command.add_argument("--goal", required=True)
    command.add_argument("--chief", required=True, help="The current coordinator thread link")
    command.add_argument("--request", required=True, help="The original user request")
    command.add_argument("--request-source", action="append", help="A source reference for the request; repeatable")
    command.add_argument("--finish-line", help="Program-wide finish-line note")
    command.add_argument("--hosting", help="Initial published command center URL")
    command.add_argument("--slug", help="Folder slug when --state is omitted (defaults to slugified --title)")
    command.add_argument("--root", type=Path, help="Override default programs root when --state is omitted")

    command = commands.add_parser("programs", help="List coordinator program folders and whether each is ready to prune")
    command.add_argument("--root", type=Path, help="Programs root (defaults to ${XDG_STATE_HOME:-~/.local/state}/coordinator/programs)")
    command.add_argument("--json", action="store_true", help="Print one JSON object on stdout")

    command = commands.add_parser("grant", parents=[shared], help="Set or update the grant, landing authority, or hosting URL")
    command.add_argument("--source", help="The user's message that authorized the grant or landing authority")
    command.add_argument("--start", dest="start_rule", help="Which owners and support tasks the coordinator may start")
    command.add_argument("--resolve", dest="resolve_rule", help="Which decisions the coordinator settles itself")
    command.add_argument("--user", dest="user_rule", help="What stays with the user")
    command.add_argument("--heartbeat", dest="heartbeat_rule", help="Heartbeat timing policy and scheduled task ID, or why none")
    command.add_argument("--landing", dest="landing_rule", help="Agreed landing scope and gates (sets landingAuthority)")
    command.add_argument("--hosting", help="Current published command center URL")
    command.add_argument("--finish-line", help="Program-wide finish-line note")

    command = commands.add_parser("failure", parents=[shared], help="Record one failed attempt or resolve an incident")
    command.add_argument("--work", required=True)
    command.add_argument("--incident", required=True)
    command.add_argument("--kind", choices=FAILURE_KINDS)
    command.add_argument("--event")
    command.add_argument("--resolve", action="store_true")

    command = commands.add_parser("work", parents=[shared], help="Add, update, scrap, or rebase a work row")
    command.add_argument("--id", required=True, help="Work ID, such as W1")
    command.add_argument("--add", action="store_true", help="Create a new work row")
    command.add_argument("--title")
    command.add_argument("--repo")
    command.add_argument("--kind", choices=("outcome", "follow-up", "support"))
    command.add_argument("--status", dest="work_state", choices=tuple(STATES), help="Work row state")
    command.add_argument("--unknown-reason")
    command.add_argument("--description")
    command.add_argument("--scope")
    command.add_argument("--finish-line", choices=tuple(FINISH_LINES))
    command.add_argument("--finish-line-reason")
    command.add_argument("--origin")
    command.add_argument("--source", dest="sources", action="append", help="Source reference; repeatable")
    command.add_argument("--blocked")
    command.add_argument("--clear-blocked", action="store_true")
    command.add_argument("--blocked-by", action="append", help="Logical dependency work ID; repeatable")
    command.add_argument("--clear-blocked-by", action="store_true")
    req = command.add_mutually_exclusive_group()
    req.add_argument("--optional", action="store_true", help="Mark proposed work outside committed scope")
    req.add_argument("--required", action="store_true", help="Mark work as required")
    command.add_argument("--provisional-basis")
    command.add_argument("--provisional-clears")
    command.add_argument("--provisional-on", action="append", help="Outcome ID this provisional work rests on; repeatable")
    command.add_argument("--clear-provisional", action="store_true")
    transition = command.add_mutually_exclusive_group()
    transition.add_argument("--scrap", action="store_true", help="Scrap this work row and clear active blockers")
    transition.add_argument("--rebase-onto", help="Move live layers' base onto this branch (and clear or retarget dead-base provisional state)")
    command.add_argument("--stack-on", help="Layer ID to set as stackedOn when rebasing onto another unmerged layer")
    command.add_argument("--decision", dest="decision_id", help="Decision ID to answer in the same commit as --scrap or --rebase-onto")
    command.add_argument("--option", dest="decision_option", type=int, help="Chosen option number for --decision")
    command.add_argument("--answer-source", help="User message that answered --decision")

    command = commands.add_parser("start", parents=[shared], help="An owner started on a work row")
    command.add_argument("--work", required=True)
    command.add_argument("--owner", required=True, help="The owner's name")
    command.add_argument("--session", help="The owner's thread link")
    command.add_argument("--mode", choices=tuple(ROUTES), default="top-level")
    command.add_argument("--route", help="Default follows --mode")
    command.add_argument("--workspace")
    command.add_argument("--replace", action="store_true", help="Replace a reconciled active owner")

    command = commands.add_parser("report", parents=[shared], help="Apply reports/<work>.md's block")
    command.add_argument("--work", required=True)

    command = commands.add_parser("answer", parents=[shared], help="The user answered a decision")
    command.add_argument("--source", help="The user's message that answered")
    command.add_argument("--decision")
    choice = command.add_mutually_exclusive_group()
    choice.add_argument("--option", type=int, help="The chosen option's number")
    choice.add_argument("--text", help="The answer in the user's words")
    choice.add_argument("--pasted", action="store_true", help="Read a copied page prompt from stdin")
    command.add_argument("--remember", help="Save a standing approval from this user answer (needs --covers and --picks)")
    command.add_argument("--covers", help="Decision class this standing approval covers (with --remember)")
    command.add_argument("--picks", help="Default pick this standing approval applies (with --remember)")
    command.add_argument("--approval-id", help="Explicit approval ID (defaults to A<N>)")
    command.add_argument("--expires", help="Optional expiry date YYYY-MM-DD (with --remember)")

    command = commands.add_parser("approval", parents=[shared], help="Add, list, or revoke program standing approvals")
    action = command.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", dest="list_approvals", action="store_true", help="List active standing approvals")
    action.add_argument("--add", action="store_true", help="Record a standing approval authorized by the user")
    action.add_argument("--revoke", metavar="ID", help="Revoke an existing standing approval by ID")
    command.add_argument("--id", dest="approval_id", help="Explicit approval ID (defaults to A<N>)")
    command.add_argument("--source", help="The user's message that authorized this standing approval")
    command.add_argument("--text", help="Plain wording of the standing approval")
    command.add_argument("--covers", help="Decision class or scope covered")
    command.add_argument("--picks", help="Default choice this approval settles")
    command.add_argument("--expires", help="Optional expiry date YYYY-MM-DD (inclusive UTC day)")

    picture_arg = paired_argument("--image", "--caption")
    command = commands.add_parser("picture", parents=[shared], help="Set an untriaged or open decision's pictures, or one option's")
    command.add_argument("--decision", required=True)
    command.add_argument("--image", dest="images", action=picture_arg, required=True,
                         help="An absolute path to a picture; repeat it, in order, for several")
    command.add_argument("--caption", dest="images", action=picture_arg, help="A caption for the --image before it")
    command.add_argument("--option", type=int, help="Give this option its one picture instead")
    command.add_argument("--shape", choices=tuple(PICTURE_SHAPES), help="How the decision's pictures sit together")

    command = commands.add_parser("resolve", parents=[shared], help="The coordinator settled a decision under triage")
    command.add_argument("--decision", required=True)
    command.add_argument("--basis", required=True, help="Why it is reversible and what settles it (standing approval, brief, or default triage)")
    choice = command.add_mutually_exclusive_group(required=True)
    choice.add_argument("--option", type=int)
    choice.add_argument("--text")

    option_arg = paired_argument("--option", "--effect")
    command = commands.add_parser("escalate", parents=[shared], help="Escalate an untriaged owner ask to the user's Inbox")
    command.add_argument("--decision", required=True)
    command.add_argument("--class", dest="reserved_class", required=True, choices=RESERVED_CLASSES,
                         help="Reserved class or grant-user hold that requires the user's decision")
    command.add_argument("--why", required=True, help="Why this reserved class or grant.user hold applies")
    command.add_argument("--option", dest="options", action=option_arg,
                         help="Replace options with structured choices: repeat --option LABEL --effect TEXT pairs")
    command.add_argument("--effect", dest="options", action=option_arg,
                         help="Effect text for the --option before it")
    command.add_argument("--meanwhile", help="Set or update what continues while open")
    command.add_argument("--recommendation", help="Set or update the recommendation rationale")
    command.add_argument("--weight", choices=("quick", "judgment"), help="Set or update Inbox card weight")
    command.add_argument("--recommended", type=int, help="Mark option N (1-based) as recommended")
    command.add_argument("--reversible", dest="reversible_opts", type=int, action="append",
                         help="Mark option N (1-based) reversible: true; repeatable")
    command.add_argument("--irreversible", dest="irreversible_opts", type=int, action="append",
                         help="Mark option N (1-based) reversible: false; repeatable")

    command = commands.add_parser("bounce", parents=[shared], help="Bounce an incomplete, premature, or self-serviceable ask back to its owner")
    command.add_argument("--decision", required=True)
    command.add_argument("--missing", required=True, help="What the owner must check, fix, or do itself before re-asking")
    gate = command.add_mutually_exclusive_group()
    gate.add_argument("--hold", action="store_true",
                      help="Keep the bounced decision gating its blocked work until superseded by a new ask or withdrawn")
    gate.add_argument("--unblock", action="store_true",
                      help="Confirm a landing-phase or ready/shown bounce was non-blocking/self-serviceable and needs no hold")

    command = commands.add_parser("reopen", parents=[shared], help="Reopen a resolved or answered decision")
    command.add_argument("--decision", required=True)
    command.add_argument("--why", required=True)
    command.add_argument("--block", dest="blocks", action="append", help="Unlanded outcome and phase as WORK_ID:PHASE; repeatable")

    command = commands.add_parser("withdraw", parents=[shared], help="Withdraw a decision and preserve its history")
    command.add_argument("--decision", required=True)
    command.add_argument("--why", required=True)

    command = commands.add_parser("move", parents=[shared], help="Transfer coordinator ownership and live owner routes")
    command.add_argument("--chief", required=True, help="The new coordinator thread link")
    command.add_argument("--takeover", action="store_true",
                         help="Transfer ownership from an unavailable chief after explicit user takeover approval")

    command = commands.add_parser("applied", parents=[shared], help="You passed answers to the owners they affect")
    command.add_argument("--decision", action="append", required=True)

    command = commands.add_parser("land", parents=[shared], help="Release a merge set, or move a landing")
    command.add_argument("--work", action="append", help="Release these ready rows as one set")
    command.add_argument("--lander")
    command.add_argument("--target")
    command.add_argument("--keep")
    command.add_argument("--landing", help="Move this landing instead")
    command.add_argument("--to", choices=("submitted", "cancelling", "landed", "withdrawn"))
    command.add_argument("--note")
    command.add_argument("--takeover", action="store_true",
                         help="With --landing and --to cancelling|withdrawn|landed, reconcile a dead chief's pending release during user-approved takeover")

    command = commands.add_parser("wait", parents=[shared], help="Record or clear a wait")
    command.add_argument("--on", required=True)
    command.add_argument("--event", help="What ends the wait")
    command.add_argument("--work")
    command.add_argument("--clear", action="store_true")

    command = commands.add_parser("discovery", parents=[shared], help="Add or route a discovery / deferred follow-up")
    command.add_argument("--id", help="Discovery ID (to route an open item, or assign on --add)")
    command.add_argument("--add", action="store_true", help="Record a new discovery")
    command.add_argument("--origin", help="Where the discovery came from (with --add)")
    command.add_argument("--work", help="Originating work ID, if any")
    command.add_argument("--text", help="What was discovered or deferred (with --add)")
    command.add_argument("--evidence", help="Location or evidence note (with --add)")
    command.add_argument("--impact", choices=DISCOVERY_IMPACTS, help="unrelated, shared-contract, or requested-scope")
    command.add_argument("--route", help="Disposition: work ID, snip ID, issue URL, or declined reason")
    command.add_argument("--reply-sent", action="store_true", help="Mark a routed discovery's held deferred PR reply sent to its PR owner")

    command = commands.add_parser("status", parents=[shared], help="Read PRs and owner threads; list what to do now")
    mode = command.add_mutually_exclusive_group()
    mode.add_argument("--turn-end", action="store_true",
                      help="Commit nothing; fail while the verdict is runnable, the record is dirty, an owner's thread state moved, or the page is behind")
    mode.add_argument("--heartbeat", action="store_true",
                      help="Commit nothing; print heartbeat: quiet, wake, or done against what was last seen")
    mode.add_argument("--brief", action="store_true", help="Summarize work and changes since the last passing turn-end")
    mode.add_argument("--shadow", action="store_true", help="Compare Blood work actions and verdict with Python")
    mode.add_argument("--exit-code", action="store_true", help="Exit 0 done, 3 waiting, 4 working, 5 runnable")
    command.add_argument("--stale-hours", type=float, default=STALE_HOURS)
    command.add_argument("--json", action="store_true", help="Print one JSON object on stdout; other output goes to stderr")
    return parser


def record_failure(args, state, at):
    from engine import run_engine

    row = work_row(state, args.work)
    failures = row.setdefault("failures", [])
    failure = next((f for f in failures if f["incident"] == args.incident), None)
    label = f"{args.work} failure {args.incident}"
    if args.resolve:
        if args.kind or args.event or failure is None:
            raise Refused("Resolve an existing incident without --kind or --event")
        failure.setdefault("resolved", at)
        return f"{label} resolved", []
    if not args.kind or not args.event:
        raise Refused("Recording a failure requires --kind and --event")
    if failure is None:
        failure = {"incident": args.incident, "kind": args.kind, "events": []}
        failures.append(failure)
    if failure["kind"] != args.kind:
        raise Refused("Incident kind changed")
    if args.event not in failure["events"]:
        if "resolved" in failure or row["state"] in TERMINAL:
            raise Refused("Cannot add an attempt to a closed incident or terminal work")
        failure["events"].append(args.event)
        failure["recovery"] = run_engine(dict(kind=args.kind, attempts=len(failure["events"])), "failure")
    return label, ["resolved" if "resolved" in failure else failure["recovery"]]


def event(args, state, at, files):
    """Apply the command's event to state; files gains each file the commit must add: its record path and content."""
    if args.command == "failure":
        return record_failure(args, state, at)
    if args.command == "grant":
        return update_grant(state, at, args.source, args.start_rule, args.resolve_rule, args.user_rule,
                            args.heartbeat_rule, args.landing_rule, args.hosting, args.finish_line)
    if args.command == "work":
        return mutate_work(state, at, args.id, args.add, args.title, args.repo, args.kind, args.work_state,
                           args.unknown_reason, args.description, args.scope, args.finish_line, args.finish_line_reason,
                           args.origin, args.blocked, args.clear_blocked, args.blocked_by, args.clear_blocked_by,
                           args.sources, args.optional, args.required, args.provisional_basis, args.provisional_clears,
                           args.provisional_on, args.clear_provisional, args.scrap, args.rebase_onto, args.stack_on,
                           args.decision_id, args.decision_option, args.answer_source)
    if args.command == "reopen":
        return reopen_decision(state, at, args.decision, args.why, args.blocks)
    if args.command == "bounce":
        return bounce_decision(state, at, args.decision, args.missing, args.hold, args.unblock)
    if args.command == "withdraw":
        return withdraw_decision(state, at, args.decision, args.why)
    if args.command == "move":
        return move_coordinator(state, args.chief, takeover=args.takeover)
    if args.command == "start":
        return start(state, at, args.work, args.owner, args.mode, args.session, args.route, args.workspace, args.replace)
    if args.command == "report":
        block, path = read_report(args.state, args.work)
        return report(state, at, args.work, block, f"reports/{path.name}", files)
    if args.command == "picture":
        images = [(adopt_picture(path, "--image", files), caption) for path, caption in args.images]
        return set_pictures(state, args.decision, images, args.option, args.shape)
    if args.command == "answer":
        if not args.source:
            raise Refused("answer needs --source: the user's message that answered")
        if args.remember is not None and not (args.covers and args.picks):
            raise Refused("--remember requires --covers and --picks")
        if args.remember is None and any(value is not None for value in (args.covers, args.picks, args.approval_id, args.expires)):
            raise Refused("--covers, --picks, --approval-id, and --expires require --remember")
        if args.pasted:
            message, notes = answer_pasted(state, at, sys.stdin.read(), args.source)
        elif args.decision and (args.option or args.text):
            row = decision_row(state, args.decision)
            message, notes = settle(state, at, args.decision, option_label(row, args.option) if args.option else args.text,
                                    "answered", source=args.source)
        else:
            raise Refused("answer needs --decision with --option or --text, or --pasted")
        if args.remember is not None:
            entry = add_program_approval(state, at, args.source, args.remember, args.covers, args.picks,
                                         args.approval_id, args.expires)
            notes.append(f"recorded standing approval {entry['id']} in program approvals")
        return message, notes
    if args.command == "approval":
        if args.add:
            entry = add_program_approval(state, at, args.source, args.text, args.covers, args.picks,
                                         args.approval_id, args.expires)
            return f"add approval {entry['id']}", []
        return revoke_program_approval(state, at, args.revoke), []
    if args.command == "resolve":
        row = decision_row(state, args.decision)
        return settle(state, at, args.decision, option_label(row, args.option) if args.option else args.text,
                      "resolved", basis=args.basis)
    if args.command == "escalate":
        return escalate_decision(state, at, args.decision, args.reserved_class, args.why,
                                 args.meanwhile, args.recommendation, args.weight, args.recommended,
                                 args.reversible_opts, args.irreversible_opts, args.options)
    if args.command == "applied":
        return applied(state, args.decision)
    if args.command == "land":
        if args.landing:
            if not args.to:
                raise Refused("moving a landing needs --to")
            return move_landing(state, at, args.landing, args.to, gh_pr, args.note)
        if not args.work:
            raise Refused("land needs --work to release, or --landing with --to")
        return release(state, at, args.work, args.lander, args.target, args.keep, args.note)
    if args.command == "discovery":
        return record_discovery(state, at, args.id, args.add, args.origin, args.work,
                                args.text, args.evidence, args.impact, args.route, args.reply_sent)
    return wait(state, at, args.on, args.event, args.work, args.clear)


def status(args, record, read_pr=gh_pr, read_thread=t3_thread):
    human = sys.stderr if args.json else sys.stdout
    with contextlib.redirect_stdout(human):
        result = check_status(args, record, read_pr, read_thread)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    if args.turn_end:
        return 0 if result["passes"] else 1
    return VERDICT_EXIT[result["verdict"]] if args.exit_code else 0


def check_status(args, record, read_pr, read_thread):
    at = now()
    if args.heartbeat:
        return heartbeat(args, record, read_pr, read_thread, at)
    if args.turn_end:
        state = validate(committed(record.file))
        check_chief_ownership(state, getattr(args, "chief_id", None))
        threads = read_owners(state, read_thread)
        result = assess(state, at, threads, args.stale_hours)
        show(result, state, bound=updates.path(record).exists())
        dirty = bool(record.dirty())
        if dirty:
            print(f"uncommitted: {record.file.name} has a change; settle it before the turn ends")
        moved = [row["id"] for row in state["work"] if row["id"] in threads and seen_moved(row, threads[row["id"]], at)]
        if moved:
            print(f"unrecorded: the owner state of {', '.join(moved)} moved since status recorded it; run status and publish")
        hb_val = state.get("grant", {}).get("heartbeat")
        heartbeat_active = result["verdict"] == "done" and not automation_cleared(hb_val)
        page_status = record.render()
        result |= {"uncommitted": dirty, "unrecorded": moved, "heartbeatActive": heartbeat_active,
                   "notes": [], "page": page_status}
        ready = page_status == "current" and not dirty and not moved and result["verdict"] != "runnable"
        notice = updates.scan(record, state, result["verdict"] == "done") if ready else None
        must_clear = heartbeat_active and not updates.reminder(record, state)
        if must_clear and (ready or not updates.path(record).exists()):
            print(
                f"heartbeat: program is done but grant.heartbeat is not cleared ({hb_val or 'unset'}); "
                f"delete the scheduled task and record `record.py grant --heartbeat \"None (program done)\"` "
                f"(see {ref('lifecycle.md', 'heartbeat')})"
            )
        result["passes"] = ready and not must_clear
        if result["passes"]:
            if notice:
                result["update"] = notice
                print(f"coordinator update: {notice}. Follow {ref('ensembles.md', 'delivery')} before ending.")
            from engine import snapshot
            record.remember(result["digest"], running=len(result["working"]), snapshot=snapshot(state, result))
            print("turn-end: pass. Reminder: show user-facing times in local time (never UTC), "
                  "and end routine wakes with a one-line acknowledgement (never empty text or a long recap).")
        else:
            print("Before ending the turn, act on each runnable line, and publish the page.")
        return result
    state = record.load()
    check_chief_ownership(state, getattr(args, "chief_id", None))
    before = copy.deepcopy(state)
    threads = read_owners(state, read_thread)
    notes = observe(state, at, read_pr, threads, args.stale_hours)
    set_next(state, args.next)
    result = assess(state, at, threads, args.stale_hours)
    brief = args.brief
    if brief or args.shadow:
        from engine import shadow
        baseline = record.seen().get("snapshot")
        comparison = shadow(state, threads, result, baseline)
        changed = comparison.pop("changed")
        result["shadow"] = comparison
        if not brief or not comparison["matches"]:
            print("Blood comparison:", json.dumps(comparison))
        if brief:
            result["changed"] = changed if baseline is not None else None
            print("Changed since turn-end:", (", ".join(changed) or "none") if baseline is not None else "no baseline")
    if state != before:
        summary = "; ".join(notes[:3]) + (f"; {len(notes) - 3} more" if len(notes) > 3 else "")
        record.save(state, f"status: {summary or 'checked'}")
    if resume_cue := record.track_running(state, len(result["working"])):
        notes.append(resume_cue)
    if result["verdict"] != "done" and (chief_note := check_chief_thread(state, read_thread)):
        notes.append(chief_note)
    for line in notes:
        print(f"note: {line}")
    if brief:
        print(result["verdict"], f"({len(state['work'])} outcomes)")
        for group in ("runnable", "working", "waiting", "attention"):
            entries = [f"{entry['id']} {entry['text'] if entry['kind'] == 'failure' else entry['kind']}"
                       for entry in result[group]]
            if entries:
                print(f"{group}: {', '.join(entries)}")
    else:
        show(result, state, bound=updates.path(record).exists())
    page_status = record.render()
    return result | {"notes": notes, "page": page_status}


def heartbeat(args, record, read_pr, read_thread, at):
    """One heartbeat tick: observe without committing, and compare with what the coordinator last saw.

    It wakes on runnable work, a changed digest, or a note not seen before: a forge fact the digest
    leaves alone, such as a base closing under provisional work, a failed read, a row gone stale
    because reads keep failing, or a large coordinator thread. It says done only
    when the committed record is done too, so the woken coordinator records the last merges first.
    """
    committed_state = validate(committed(record.file))
    committed_chief = chief_thread_id(committed_state.get("chief"))
    if mismatch := chief_mismatch(committed_state, getattr(args, "chief_id", None)):
        print(f"heartbeat: not-chief (committed chief is {mismatch[1]}). "
              "Delete this stale heartbeat task and end the turn with a one-line note without acting on the record.")
        return {"verdict": "waiting", "digest": None, "runnable": [], "working": [], "waiting": [],
                "attention": [], "heartbeat": "not-chief", "notes": []}
    threads = read_owners(committed_state, read_thread)
    state = copy.deepcopy(committed_state)
    raw_notes = observe(state, at, read_pr, threads, args.stale_hours)
    result = assess(state, at, threads, args.stale_hours)
    committed_done = (result["verdict"] == "done"
                      and assess(committed_state, at, threads, args.stale_hours)["verdict"] == "done")
    if result["verdict"] != "done" and (chief_note := check_chief_thread(committed_state, read_thread)):
        keyed = (f"chief ({committed_chief}): coordinator thread is large; keep this thread and read the committed record "
                 f"(see {ref('lifecycle.md', 'heartbeat')})"
                 if "coordinator thread is large" in chief_note
                 else f"chief ({committed_chief}): {chief_note.removeprefix('chief: ')}")
        raw_notes.append(keyed)
    notice = updates.reminder(record, committed_state)
    observed = {re.sub(r"(could not read \S+): .*", r"\1", note) for note in raw_notes}
    stale = {f"{entry['id']}: not observed since {entry['since']}" for entry in result["attention"] if entry["kind"] == "stale"}
    notes = sorted(observed | stale)
    seen = record.seen()
    fresh = [note for note in notes if note not in seen["notes"]]
    record.remember(result["digest"], notes)
    skill = Path(__file__).resolve().parents[1] / "SKILL.md"
    if notice and notice != "in-flight":
        fresh.append(f"coordinator update: {notice}. Follow {ref('ensembles.md', 'delivery')}")
    done = committed_done and not fresh and not notice
    if done:
        tick = "done"
        if updates.path(record).exists():
            print(f"heartbeat: done. Verify the final reply before clearing the heartbeat under {ref('ensembles.md', 'delivery')}.")
        else:
            print("heartbeat: done. Check chief in HEAD:program.json. Delete the scheduled task in the record's "
                  f"grant.heartbeat, then finish the program under {skill}.")
    elif fresh or result["verdict"] not in QUIET or seen["digest"] != result["digest"]:
        tick = "wake"
        print(f"heartbeat: wake. Check chief in HEAD:program.json. Re-read {skill}, run status, and act on what it lists.")
        for note in fresh:
            print(f"note: {note}")
        show(result, state, bound=updates.path(record).exists())
    else:
        tick = "quiet"
        print(f"heartbeat: quiet ({result['verdict']}, digest {result['digest']}). Skip SKILL.md and end the turn with a one-line acknowledgement (never empty text).")
    return result | {"heartbeat": tick, "notes": fresh}


def list_programs(root, as_json=False):
    """Inventory coordinator program folders under root with deterministic prune-readiness facts."""
    root = programs_root(root)
    candidates = []
    if root.is_dir():
        for entry in sorted(root.iterdir()):
            if not entry.is_dir() or entry.is_symlink():
                continue
            nested = entry / "record"
            if nested.is_dir() and not nested.is_symlink() and ((nested / ".git").exists() or (nested / "program.json").exists()):
                candidates.append((entry, nested, True))
            elif (entry / ".git").exists() or (entry / "program.json").exists():
                candidates.append((entry, entry, False))
    at = now()
    items = []
    for container, record_dir, is_nested in candidates:
        state_file = record_dir / "program.json"
        try:
            rec_status = repo_status(record_dir)
            if rec_status is None:
                raise ValueError(f"{record_dir} is not a standalone git repository")
            state = validate(committed(state_file))
            assessment = assess(state, at, recorded_threads(state))
            pending_landings = sum(1 for row in state.get("landings", []) if row["state"] in PENDING_LANDINGS)
            open_decisions = sum(1 for row in state["decisions"] if row["status"] == "open")
            open_discoveries = sum(1 for row in state.get("discoveries", [])
                                   if row.get("status") == "open" or row.get("reply") == "pending")
            grant = state.get("grant", {})
            site_dir = container / "site"
            has_site = is_nested and (site_dir.exists() or site_dir.is_symlink())
            site_dirty = False
            if has_site:
                if site_dir.is_symlink() or not site_dir.is_dir():
                    site_dirty = True
                else:
                    site_children = list(site_dir.iterdir())
                    reopened = site_dir / ".sites-checkout"
                    site_repo = reopened if (len(site_children) == 1 and site_children[0] == reopened and reopened.is_dir() and not reopened.is_symlink()) else site_dir
                    site_status = repo_status(site_repo)
                    site_dirty = bool(site_status) if site_status is not None else bool(site_children)
            extra = sorted(p.name for p in container.iterdir() if p.name not in {"record", "site"}) if is_nested else []
            keep = []
            if not state["work"]:
                keep.append("no-work")
            if assessment["verdict"] != "done":
                keep.append(f"verdict={assessment['verdict']}")
            if rec_status:
                keep.append("record-dirty")
            if site_dirty:
                keep.append("site-dirty")
            if extra:
                keep.append(f"extra={','.join(extra)}")
            if pending_landings:
                keep.append(f"pending-landings={pending_landings}")
            if open_discoveries:
                keep.append(f"open-discoveries={open_discoveries}")
            if not automation_cleared(grant.get("heartbeat")):
                keep.append(f"heartbeat={grant.get('heartbeat') or 'unset'}")
            items.append({
                "program": str(container),
                "state": str(state_file),
                "title": state["title"],
                "verdict": assessment["verdict"],
                "workCount": len(state["work"]),
                "allTerminal": bool(state["work"]) and all(row["state"] in TERMINAL for row in state["work"]),
                "dirty": bool(rec_status) or site_dirty or bool(extra),
                "pendingLandings": pending_landings,
                "openDecisions": open_decisions,
                "openDiscoveries": open_discoveries,
                "hasSite": has_site,
                "updatedAt": git(state_file, "log", "-1", "--format=%cI").strip(),
                "heartbeat": grant.get("heartbeat"),
                "keepReasons": keep,
                "readyToPrune": not keep,
            })
        except (OSError, ValueError) as error:
            items.append({"program": str(container), "state": str(state_file), "error": str(error), "readyToPrune": False})
    if as_json:
        print(json.dumps({"root": str(root), "programs": items}, ensure_ascii=False))
        return 0
    if not items:
        print(f"No programs under {root}")
        return 0
    for item in items:
        if "error" in item:
            print(f"{item['program']} | invalid: {item['error']} | prune=keep")
            continue
        extras = (["site"] if item["hasSite"] else []) + item["keepReasons"]
        suffix = f" | {' | '.join(extras)}" if extras else ""
        print(f"{item['program']} | {item['title']} | verdict={item['verdict']} | work={item['workCount']} | "
              f"updated={item['updatedAt']} | prune={'ready' if item['readyToPrune'] else 'keep'}{suffix}")
    return 0


def list_approvals(record):
    """Print active (non-revoked, non-expired) standing approvals in the program record (read-only)."""
    today = now()[:10]
    rows = [row for row in record.load().get("approvals", [])
            if "revoked" not in row and row.get("expires", "9999-99-99") >= today]
    if not rows:
        print("No active standing approvals.")
        return 0
    for row in rows:
        exp = f" (expires {row['expires']})" if "expires" in row else ""
        print(f"{row['id']}: covers={row['covers']} | picks={row['picks']} | {row['text']}{exp}")
    return 0


def main(argv=None):
    args = arguments().parse_args(argv)
    try:
        if args.command == "programs":
            return list_programs(args.root, args.json)
        if args.command == "init":
            if args.state is not None and (args.slug is not None or args.root is not None):
                raise Refused("--slug and --root apply only when --state is omitted")
            state_path = args.state or default_state_path(args.title, args.slug, args.root)
            record = Record(state_path, args.page)
            state = build_init_state(args.title, args.goal, args.chief, args.request,
                                     args.next, args.request_source, args.finish_line, args.hosting)
            check_chief_ownership(state)
            record.create(state, f"init: {args.title}")
            record.render()
            return 0
        record = Record(args.state, args.page)
        if args.command == "approval" and args.list_approvals:
            return list_approvals(record)
        if args.command == "status":
            return status(args, record)
        state = record.load()
        if args.command == "land" and args.takeover and not (args.landing and args.to in TAKEOVER_LAND_STATES):
            raise Refused("--takeover on land applies only with --landing and --to cancelling, withdrawn, or landed")
        allow_takeover = args.command in ("move", "land") and args.takeover
        if (args.command == "move" or allow_takeover) and updates.path(record).exists():
            raise Refused("Keep the existing ensemble conversation and Operations thread")
        check_chief_ownership(state, getattr(args, "chief_id", None), takeover=allow_takeover)
        before = copy.deepcopy(state)
        files = {}
        message, notes = event(args, state, now(), files)
        if args.command != "failure" or state != before:
            set_next(state, args.next)
        if state == before:
            print(f"unchanged: {message}")
        else:
            record.save(state, message, files)
            if args.command == "start":
                if resume_cue := record.track_running(state, max(record.seen()["running"] or 0, 1)):
                    notes.append(resume_cue)
        for note in notes:
            print(f"note: {note}")
        if args.command != "move":
            record.render()
        return 1 if any(note.startswith("ask again") for note in notes) else 0
    except (Refused, OSError, ValueError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
