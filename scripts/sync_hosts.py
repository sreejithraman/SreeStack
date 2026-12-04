#!/usr/bin/env python3
"""Sync SreeStack skills, instructions, and settings into each host's home directory.

Each top-level <host>/setup.json names that host's destinations relative to
home, its instruction sources relative to the repository, and any skill exclusions.
Sync also merges the public settings templates listed in host_settings.py.
Supports the macOS system Python (3.9) because Git hooks may run it.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import itertools
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile

import host_settings

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
RETIRED_INSTRUCTIONS = (ROOT / "global" / "AGENTS.md",)
MANIFEST_KEYS = {
    "skills", "instructions", "instructions_source", "instructions_sources",
    "rules", "rule_sources", "include_machine", "exclude",
}
MACHINE_SOURCE = ".agents/MACHINE.md"
MACHINE_RULE = "sreestack-machine.md"
RULE_NAME = re.compile(r"sreestack-[^/\x00]*\.md")
BUILT_MARKER = (
    b"<!-- Built by SreeStack scripts/sync_hosts.py. "
    b"Edit the sources in the host manifest and ~/.agents/MACHINE.md. -->"
)
MAIN_BRANCH = "refs/heads/main"
HOOK_EVENT = "reference-transaction"
HANDLER_NAME = "sreestack-host-sync"
HANDLER_MARKER = "# Installed by SreeStack scripts/sync_hosts.py --install-hooks."
VENV_PYTHON = ".venv/bin/python"
# Git runs this hook for ref updates in every worktree, so it must skip
# unrelated updates before reading checkout files or config, and must never
# fail the preparing or prepared phases (that would abort the Git command).
HANDLER_SCRIPT = f"""#!/bin/sh
{HANDLER_MARKER}
# Syncs host setup after a committed update to main or HEAD in the primary
# checkout with main checked out. Git ignores this phase's exit status.
relevant=
while read -r _ _ ref; do
  case $ref in HEAD | {MAIN_BRANCH}) relevant=1 ;; esac
done
[ "$1" = committed ] && [ -n "$relevant" ] || exit 0
[ "$(git rev-parse --absolute-git-dir 2>/dev/null)" = \\
  "$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" ] || exit 0
[ "$(git symbolic-ref -q HEAD)" = {MAIN_BRANCH} ] || exit 0
root="$(git rev-parse --show-toplevel)"
script="$root/scripts/sync_hosts.py"
python="$root/{VENV_PYTHON}"
[ -x "$python" ] || python=python3
if [ ! -f "$script" ]; then
  echo "sreestack: $script is missing" >&2
elif ! command -v "$python" >/dev/null 2>&1; then
  echo "sreestack: python3 is not on Git's PATH" >&2
elif "$python" "$script" --hook; then
  exit 0
fi
echo "sreestack: host sync failed. The Git operation completed and was not rolled" \\
  "back. Fix the problem above, run {VENV_PYTHON} scripts/sync_hosts.py, then confirm" \\
  "with {VENV_PYTHON} scripts/sync_hosts.py --check." >&2
exit 1
"""
CHAIN_SCRIPT = f"""# BEGIN SreeStack host sync
sreestack_handler="$(git rev-parse --path-format=absolute --git-common-dir)/hooks/{HANDLER_NAME}"
if [ -x "$sreestack_handler" ] && \\
   sreestack_refs=$(mktemp "${{TMPDIR:-/tmp}}/sreestack-refs.XXXXXX"); then
  cat > "$sreestack_refs" || {{ rm -f "$sreestack_refs"; exit 1; }}
  "$sreestack_handler" "$@" < "$sreestack_refs" || :
  exec < "$sreestack_refs"
  rm -f "$sreestack_refs"
fi
# END SreeStack host sync"""


class SetupError(Exception):
    pass


@dataclass(frozen=True)
class Host:
    skills: Path
    instructions: Path | None
    instructions_source: Path | None
    instructions_sources: tuple[Path, ...]
    rules: Path | None
    rule_sources: tuple[tuple[str, Path], ...]
    include_machine: bool
    exclude: frozenset


@dataclass(frozen=True)
class Change:
    action: str
    path: Path
    target: Path | None = None
    content: bytes | None = None
    backup: bool = False


@dataclass
class Plan:
    changes: list
    conflicts: list


def skill_names() -> list:
    return sorted(path.name for path in SKILLS.iterdir() if (path / "SKILL.md").is_file())


def home_path(home: Path, manifest: Path, key: str, value, *, check_parent: bool = False) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise SetupError(f"{manifest}: {key} must be a non-empty path relative to home")
    relative = Path(value)
    path = home / relative
    if (not relative.parts or relative.is_absolute() or ".." in relative.parts
            or (check_parent and not Path(os.path.realpath(path.parent)).is_relative_to(home.resolve()))):
        raise SetupError(f"{manifest}: {key} must stay inside home: {value!r}")
    return path


def repo_file(manifest: Path, key: str, value) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise SetupError(f"{manifest}: {key} must be a non-empty path inside the repository")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise SetupError(f"{manifest}: {key} must stay inside the repository: {value!r}")
    target = ROOT / relative
    resolved = Path(os.path.realpath(target))
    root_real = Path(os.path.realpath(ROOT))
    if root_real not in resolved.parents:
        raise SetupError(f"{manifest}: {key} must stay inside the repository: {value!r}")
    if not target.is_file():
        raise SetupError(f"{manifest}: {key} does not exist: {value!r}")
    return target


def load_hosts(home: Path) -> list:
    known = set(skill_names())
    hosts = []
    for manifest in sorted(ROOT.glob("*/setup.json")):
        label = manifest.relative_to(ROOT)
        try:
            data = json.loads(manifest.read_text())
        except json.JSONDecodeError as error:
            raise SetupError(f"{label}: invalid JSON: {error}") from error
        if not isinstance(data, dict):
            raise SetupError(f"{label}: expected a JSON object")
        unknown_keys = set(data) - MANIFEST_KEYS
        if unknown_keys:
            raise SetupError(f"{label}: unknown keys: {', '.join(sorted(unknown_keys))}")
        exclude = data.get("exclude", [])
        if not isinstance(exclude, list) or not all(isinstance(name, str) for name in exclude):
            raise SetupError(f"{label}: exclude must be a list of skill names")
        unknown_skills = set(exclude) - known
        if unknown_skills:
            raise SetupError(f"{label}: unknown skills in exclude: {', '.join(sorted(unknown_skills))}")
        has_instructions = "instructions" in data
        has_source = "instructions_source" in data
        has_sources = "instructions_sources" in data
        has_rules = "rules" in data
        if has_source and not has_instructions:
            raise SetupError(f"{label}: instructions_source requires instructions")
        if has_sources and not has_instructions:
            raise SetupError(f"{label}: instructions_sources requires instructions")
        if sum((has_source, has_sources, has_rules)) > 1:
            raise SetupError(f"{label}: choose one of instructions_source, instructions_sources, or rules")
        sources = data.get("instructions_sources", [])
        if has_sources and (not isinstance(sources, list) or not sources):
            raise SetupError(f"{label}: instructions_sources must be a non-empty list of repo paths")
        include_machine = data.get("include_machine", False)
        if not isinstance(include_machine, bool):
            raise SetupError(f"{label}: include_machine must be a boolean")
        if include_machine and not (has_sources or has_rules):
            raise SetupError(f"{label}: include_machine requires instructions_sources or rules")
        if has_rules != ("rule_sources" in data):
            raise SetupError(f"{label}: rules and rule_sources must be set together")
        rule_sources = data.get("rule_sources", {})
        if not isinstance(rule_sources, dict):
            raise SetupError(f"{label}: rule_sources must be an object mapping filenames to repo paths")
        for name in rule_sources:
            if not RULE_NAME.fullmatch(name) or name == MACHINE_RULE:
                raise SetupError(f"{label}: invalid rule_sources filename: {name!r}")
        instructions = (
            home_path(home, label, "instructions", data["instructions"], check_parent=has_sources)
            if has_instructions else None
        )
        instructions_source = (
            repo_file(label, "instructions_source", data["instructions_source"])
            if has_source else None
        )
        hosts.append(Host(
            skills=home_path(home, label, "skills", data.get("skills")),
            instructions=instructions,
            instructions_source=instructions_source,
            instructions_sources=tuple(
                repo_file(label, "instructions_sources", value) for value in sources
            ),
            rules=home_path(home, label, "rules", data["rules"], check_parent=True) if has_rules else None,
            rule_sources=tuple(
                (name, repo_file(label, f"rule_sources[{name!r}]", value))
                for name, value in rule_sources.items()
            ),
            include_machine=include_machine,
            exclude=frozenset(exclude),
        ))
    for key in ("skills", "instructions", "rules"):
        paths = [
            destination_key(getattr(host, key))
            for host in hosts
            if getattr(host, key) is not None
        ]
        if len(paths) != len(set(paths)):
            raise SetupError(f"hosts share a {key} path; give each host its own destination")
    if not hosts:
        raise SetupError("no */setup.json host manifests found")
    return hosts


def resolves_to(path: Path, target: Path) -> bool:
    return os.path.realpath(path) == os.path.realpath(target)


def owned_skill_link(entry: Path) -> bool:
    """A link is ours only when it resolves to a direct child of this checkout's skills/."""
    return entry.is_symlink() and Path(os.path.realpath(entry)).parent == Path(os.path.realpath(SKILLS))


def owned_instruction_link(entry: Path, managed_targets: set) -> bool:
    """A link is ours only when it resolves to a recognized instruction source."""
    return entry.is_symlink() and os.path.realpath(entry) in managed_targets


def link_identity(path: Path) -> tuple | None:
    """Filesystem identity of path itself without following a final symlink."""
    try:
        stat = os.lstat(path)
    except OSError:
        return None
    return (stat.st_dev, stat.st_ino)


def destination_key(path: Path) -> tuple:
    identity = link_identity(path)
    if identity is not None:
        return ("inode", identity)
    return ("path", os.path.realpath(path.parent), path.name)


def chains_through(entry: Path, target_identities: set, target_path: Path | None = None) -> bool:
    """Check for a destination by identity or its path if it does not exist yet."""
    if not target_identities and target_path is None:
        return False
    current = entry
    seen = set()
    while current.is_symlink():
        ident = link_identity(current)
        if ident is None or ident in seen:
            return False
        seen.add(ident)
        parent_real = os.path.realpath(current.parent)
        raw = os.readlink(current)
        if raw in (".", "..") or raw.endswith(("/", "/.", "/..")):
            return False
        candidate = Path(raw) if os.path.isabs(raw) else Path(parent_real) / raw
        next_path = Path(os.path.realpath(candidate.parent)) / candidate.name
        next_ident = link_identity(next_path)
        if next_ident in target_identities or next_path == target_path:
            return True
        current = next_path
    return False


def plan_skills(host: Host, names: list, plan: Plan) -> None:
    wanted = {name: SKILLS / name for name in names if name not in host.exclude}
    directory = host.skills
    existing = {}
    if directory.is_symlink():
        if not resolves_to(directory, SKILLS):
            plan.conflicts.append(
                f"{directory}: symlink to {os.readlink(directory)} is not this checkout's skills/; "
                "move it aside to let SreeStack manage it"
            )
            return
        plan.changes.append(Change("replace-root-link", directory, SKILLS))
    elif directory.exists() and not directory.is_dir():
        plan.conflicts.append(f"{directory}: expected a directory")
        return
    elif not directory.exists():
        plan.changes.append(Change("create-dir", directory))
    else:
        existing = {entry.name: Path(entry.path) for entry in os.scandir(directory)}

    for name, entry in sorted(existing.items()):
        target = wanted.pop(name, None)
        if not owned_skill_link(entry):
            if target:
                plan.conflicts.append(
                    f"{entry}: already exists and is not a SreeStack skill link; move it aside to link {name}"
                )
        elif not target:
            plan.changes.append(Change("remove", entry))
        elif os.readlink(entry) != str(target):
            plan.changes.append(Change("relink", entry, target))
    for name, target in sorted(wanted.items()):
        plan.changes.append(Change("link", directory / name, target))


def plan_instructions(
    host: Host,
    plan: Plan,
    retired_targets: set,
    managed_targets: set,
    other_host_ids: set,
    same_source_direct_ids: set,
) -> None:
    path = host.instructions
    if path is None:
        return
    source = host.instructions_source
    if source is None:
        if owned_instruction_link(path, retired_targets):
            plan.changes.append(Change("remove", path))
        return
    if not os.path.lexists(path):
        plan.changes.append(Change("link", path, source))
    elif resolves_to(path, source) and not chains_through(path, other_host_ids):
        return
    elif owned_instruction_link(path, managed_targets):
        if chains_through(path, same_source_direct_ids) and not chains_through(path, other_host_ids):
            return
        plan.changes.append(Change("relink", path, source))
    elif path.is_file() and path.read_bytes() == source.read_bytes():
        plan.changes.append(Change("backup-and-link", path, source))
    else:
        label = source.relative_to(ROOT)
        plan.conflicts.append(
            f"{path}: differs from {label}; merge its guidance there or move it aside"
        )


def instruction_layer(content: bytes) -> bytes:
    """Keep a layer intact unless it consists only of blanks, headings and markers."""
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or re.match(rb"^#{1,6}(?:[ \t]|$)", line):
            continue
        if line.startswith(b"<!--") and line.endswith(b"-->"):
            continue
        return content.strip(b"\r\n")
    return b""


def plan_instruction_build(host: Host, machine: Path | None, managed_targets: set, plan: Plan) -> None:
    path = host.instructions
    sources = host.instructions_sources
    if machine is not None and host.include_machine:
        sources += (machine,)
    contents = [source.read_bytes() for source in sources]
    layers = filter(None, map(instruction_layer, contents))
    content = b"\n\n".join((BUILT_MARKER, *layers)) + b"\n"
    action = Change("build", path, content=content)
    if not os.path.lexists(path) or owned_instruction_link(path, managed_targets):
        plan.changes.append(action)
        return
    if not path.is_symlink() and path.is_file():
        current = path.read_bytes()
        if current.split(b"\n", 1)[0] == BUILT_MARKER:
            if current != content or stat.S_IMODE(path.stat().st_mode) != 0o644:
                plan.changes.append(action)
            return
        if current in contents:
            plan.changes.append(Change("build", path, content=content, backup=True))
            return
    plan.conflicts.append(
        f"{path}: already exists and is not a SreeStack instruction file; "
        "move it aside to build the instruction layers"
    )


def plan_instruction_builds(hosts: list, machine: Path | None, managed_targets: set,
                            retired_targets: set, plan: Plan) -> None:
    for host in hosts:
        if not host.instructions_sources:
            continue
        path = host.instructions
        identity = link_identity(path)
        physical_path = Path(os.path.realpath(path.parent)) / path.name
        aliases = [
            other.instructions for other in hosts
            if other.rules is not None and other.instructions is not None
            and other.instructions.is_symlink()
            and not owned_instruction_link(other.instructions, retired_targets)
            and chains_through(
                other.instructions, {identity} if identity is not None else set(), physical_path,
            )
        ]
        if aliases:
            for alias in aliases:
                plan.conflicts.append(
                    f"{alias}: shares {host.instructions} with another host; "
                    "move it aside to keep each host's instructions separate"
                )
            continue
        try:
            plan_instruction_build(host, machine, managed_targets, plan)
        except OSError as error:
            plan.conflicts.append(f"{host.instructions}: could not read instructions: {error}")


def plan_rules(host: Host, machine: Path, machine_exists: bool, plan: Plan) -> None:
    directory = host.rules
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        plan.conflicts.append(f"{directory}: expected a real directory for SreeStack rule links")
        return
    wanted = dict(host.rule_sources)
    if host.include_machine:
        wanted[MACHINE_RULE] = machine if machine_exists else None
    machine_target = Path(os.path.realpath(machine))
    if directory.exists():
        for entry in sorted(directory.iterdir()):
            reserved = entry.name in wanted
            target = wanted.pop(entry.name, None)
            owned = False
            if entry.is_symlink() and RULE_NAME.fullmatch(entry.name):
                resolved = Path(os.path.realpath(entry))
                owned = resolved.is_relative_to(ROOT) or resolved == machine_target
            if not owned:
                if reserved:
                    plan.conflicts.append(
                        f"{entry}: already exists and is not a SreeStack rule link; move it aside"
                    )
            elif target is None:
                plan.changes.append(Change("remove", entry))
            elif os.readlink(entry) != str(target):
                plan.changes.append(Change("relink", entry, target))
    for name, target in sorted(wanted.items()):
        if target is not None:
            plan.changes.append(Change("link", directory / name, target))


def make_plan(home: Path) -> Plan:
    hosts = load_hosts(home)
    names = skill_names()
    plan = Plan([], [])
    for host in hosts:
        plan_skills(host, names, plan)
    retired_targets = {os.path.realpath(path) for path in RETIRED_INSTRUCTIONS}
    source_real = {
        host: (os.path.realpath(host.instructions_source) if host.instructions_source is not None else None)
        for host in hosts
    }
    managed_targets = retired_targets | {target for target in source_real.values() if target is not None}
    managed_targets.update(os.path.realpath(source) for host in hosts for source in host.instructions_sources)
    managed_targets.update(os.path.realpath(source) for host in hosts for _, source in host.rule_sources)
    machine = home / MACHINE_SOURCE
    machine_exists = False
    if any(host.include_machine for host in hosts):
        machine_exists = machine.is_file()
        if os.path.lexists(machine) and (machine.is_symlink() or not machine_exists):
            raise SetupError(f"{machine}: expected a regular file for shared machine instructions")
        managed_targets.add(os.path.realpath(machine))
    host_identities = {
        host: (link_identity(host.instructions) if host.instructions is not None else None)
        for host in hosts
    }
    # Legacy links may depend on paths that are about to be replaced or removed.
    for host in (h for h in hosts if h.instructions_source is not None):
        other_host_ids = {
            host_identities[other]
            for other in hosts
            if other is not host
            and host_identities[other] is not None
            and source_real[other] != source_real[host]
        }
        same_source_direct_ids = set()
        if host.instructions is not None and source_real[host] is not None:
            host_ids = {host_identities[host]} if host_identities[host] is not None else set()
            for other in hosts:
                if (
                    other is not host
                    and host_identities[other] is not None
                    and source_real[other] == source_real[host]
                    and (
                        resolves_to(other.instructions, other.instructions_source)
                        or owned_instruction_link(other.instructions, managed_targets)
                    )
                    and not chains_through(other.instructions, host_ids | other_host_ids)
                ):
                    same_source_direct_ids.add(host_identities[other])
        plan_instructions(
            host,
            plan,
            retired_targets,
            managed_targets,
            other_host_ids,
            same_source_direct_ids,
        )
    plan_instruction_builds(
        hosts, machine if machine_exists else None, managed_targets, retired_targets, plan,
    )
    for host in hosts:
        if host.rules is not None:
            plan_rules(host, machine, machine_exists, plan)
        if host.instructions_source is None and not host.instructions_sources:
            plan_instructions(host, plan, retired_targets, managed_targets, set(), set())
    return plan


def replace_with_link(path: Path, target: Path) -> None:
    """Atomically point path at target through a temporary name this call creates."""
    while True:
        temporary = path.with_name(f".{path.name}.sreestack-{secrets.token_hex(6)}")
        try:
            os.symlink(target, temporary)
            break
        except FileExistsError:
            continue
    try:
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink()
        raise


def back_up(path: Path) -> Path:
    """Keep a copy of path under a new backup name without replacing anything."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    for suffix in itertools.count():
        backup = path.with_name(f"{path.name}.backup-{stamp}" + (f"-{suffix}" if suffix else ""))
        try:
            if path.is_symlink():
                os.symlink(os.readlink(path), backup)
            else:
                os.link(path, backup)
            return backup
        except FileExistsError:
            continue


def replace_with_file(path: Path, content: bytes, mode: int) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def apply(change: Change) -> str:
    path, target = change.path, change.target
    if change.action == "create-dir":
        path.mkdir(parents=True)
        return f"created {path}"
    if change.action == "replace-root-link":
        path.unlink()
        path.mkdir()
        return f"replaced {path} -> {target} with a directory of skill links"
    if change.action == "remove":
        path.unlink()
        return f"removed stale {path}"
    if change.action == "relink":
        replace_with_link(path, target)
        return f"relinked {path} -> {target}"
    if change.action == "backup-and-link":
        backup = back_up(path)
        replace_with_link(path, target)
        return f"backed up {path} as {backup.name} and linked it -> {target}"
    if change.action == "build":
        path.parent.mkdir(parents=True, exist_ok=True)
        backup = back_up(path) if change.backup else None
        replace_with_file(path, change.content, 0o644)
        return f"backed up {path} as {backup.name} and built it" if backup else f"built {path}"
    if change.action == "link":
        path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, path)
        return f"linked {path} -> {target}"
    raise ValueError(f"unknown change action: {change.action}")


def describe(change: Change) -> str:
    if change.target is None:
        return f"would {change.action} {change.path}"
    return f"would {change.action} {change.path} -> {change.target}"


def git(*args: str) -> str | None:
    result = subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True)
    return result.stdout.strip() if result.returncode == 0 else None


def git_dirs() -> tuple | None:
    """Return (git dir, common dir) of this checkout, or None outside Git."""
    output = git("rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir")
    return tuple(output.splitlines()) if output else None


def checkouts() -> list:
    """Return every checkout of this repository, starting with the primary one."""
    listing = git("worktree", "list", "--porcelain", "-z")
    if listing is None:
        raise SetupError(f"could not list the checkouts of {ROOT}")
    return [Path(field[len("worktree "):]) for field in listing.split("\0")
            if field.startswith("worktree ")]


def require_primary() -> Path:
    dirs = git_dirs()
    if dirs is None:
        raise SetupError(f"{ROOT} is not a Git checkout; sync from your stable clone")
    git_dir, common_dir = dirs
    if git_dir != common_dir:
        raise SetupError(
            f"{ROOT} is a linked worktree; sync from your stable clone so links "
            "never point at temporary checkouts"
        )
    return Path(common_dir)


def require_stable_main() -> Path:
    common = require_primary()
    if git("symbolic-ref", "-q", "HEAD") != MAIN_BRANCH:
        raise SetupError(f"{ROOT} does not have main checked out; switch it back to main to sync")
    return common


def locked():
    """Serialize syncs from this repository, including concurrent Git hooks."""
    dirs = git_dirs()
    directory = Path(dirs[1]) if dirs else Path(tempfile.gettempdir())
    handle = open(directory / "sreestack-sync.lock", "w")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def sync(home: Path, check: bool, quiet: bool = False) -> int:
    with locked():
        common = require_stable_main()
        if not check:
            hooks = common / "hooks"
            if (hooks / HANDLER_NAME).exists():
                install_handler(hooks)
        plan = make_plan(home)
        # Settings go first so sync creates a missing host folder with private modes.
        settings, refused = host_settings.merge_all(ROOT, home, checkouts(), check)
        plan.conflicts = refused + plan.conflicts
        for change in settings:
            print(change)
        if check:
            for change in plan.changes:
                print(describe(change))
        else:
            failed_paths = []
            for change in plan.changes:
                target_id = link_identity(change.path) if change.action == "remove" else None
                if target_id is not None and any(
                    chains_through(failed, {target_id}) for failed in failed_paths
                ):
                    plan.conflicts.append(
                        f"{change.path}: kept because a dependent link update failed"
                    )
                    continue
                try:
                    print(apply(change))
                except OSError as error:
                    failed_paths.append(change.path)
                    plan.conflicts.append(f"{change.path}: could not {change.action}: {error}")
    for conflict in plan.conflicts:
        print(f"conflict: {conflict}", file=sys.stderr)
    pending = settings or plan.changes
    if plan.conflicts or (check and pending):
        return 1
    if not pending and not quiet:
        print(f"Host setup in {home} is up to date.")
    return 0


def run_hook() -> int:
    home = git("config", "--get", "sreestack.home")
    if not home:
        raise SetupError("sreestack.home is unset; rerun scripts/sync_hosts.py --install-hooks")
    return sync(Path(home), check=False, quiet=True)


def install_handler(hooks: Path) -> Path:
    handler = hooks / HANDLER_NAME
    if os.path.lexists(handler) and (
        handler.is_symlink() or not handler.read_text().startswith(f"#!/bin/sh\n{HANDLER_MARKER}")
    ):
        raise SetupError(f"{handler} already exists and was not installed by SreeStack; move it aside")
    if handler.is_file() and handler.read_text() == HANDLER_SCRIPT and os.access(handler, os.X_OK):
        return handler
    hooks.mkdir(exist_ok=True)
    replace_with_file(handler, HANDLER_SCRIPT.encode(), 0o755)
    return handler


def hook_runs_handler(hook: Path, handler: Path) -> bool:
    if hook.is_symlink() and resolves_to(hook, handler):
        return hook.is_file() and os.access(hook, os.X_OK)
    if not hook.is_file() or not os.access(hook, os.X_OK):
        return False
    before, marker, _ = hook.read_text(errors="replace").partition(CHAIN_SCRIPT)
    return bool(marker) and all(not line.strip() or line.lstrip().startswith("#")
                                for line in before.splitlines())


def check_hooks(home: Path) -> int:
    hooks = require_stable_main() / "hooks"
    handler = hooks / HANDLER_NAME
    hooks_path = git("config", "--get", "core.hooksPath")
    hook = (ROOT / Path(hooks_path).expanduser() if hooks_path else hooks) / HOOK_EVENT
    problems = []
    if (handler.is_symlink() or not handler.is_file()
            or handler.read_text(errors="replace") != HANDLER_SCRIPT
            or not os.access(handler, os.X_OK)):
        problems.append("host-sync handler is missing, stale, or not executable")
    if not hook_runs_handler(hook, handler):
        problems.append(f"{hook} does not start with the SreeStack integration")
    if git("config", "--get", "sreestack.home") != str(home):
        problems.append("sreestack.home does not match the requested home")
    for problem in problems:
        print(f"sreestack: {problem}; rerun --install-hooks from {ROOT}", file=sys.stderr)
    if not problems:
        print(f"Host sync hook in {ROOT} is up to date.")
    return int(bool(problems))


def install_hooks(home: Path) -> int:
    hooks = require_stable_main() / "hooks"
    handler = install_handler(hooks)
    subprocess.run(["git", "config", "--local", "sreestack.home", str(home)], cwd=ROOT, check=True)
    hooks_path = git("config", "--get", "core.hooksPath")
    hook = (ROOT / Path(hooks_path).expanduser() if hooks_path else hooks) / HOOK_EVENT
    if not hooks_path and not os.path.lexists(hook):
        os.symlink(HANDLER_NAME, hook)
    if hook_runs_handler(hook, handler):
        print(f"{hook} runs {handler}; it syncs {home} when {ROOT} updates main.")
        return 0
    reason = f"core.hooksPath is {hooks_path}" if hooks_path else f"{hook} already exists"
    print(
        f"sreestack: installed {handler} and set sreestack.home, but {reason}. "
        f"SreeStack will not change your hooks. Add this block to {hook} immediately "
        "after its shebang, before any commands (create it with #!/bin/sh and make it "
        "executable if needed), then rerun --install-hooks to confirm:\n\n"
        f"{CHAIN_SCRIPT}\n",
        file=sys.stderr,
    )
    return 1


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check-hooks", action="store_true",
        help="check the installed handler, reference hook, and home configuration",
    )
    mode.add_argument(
        "--check", action="store_true",
        help="report needed changes without changing host files; exit 0 only when up to date",
    )
    mode.add_argument(
        "--install-hooks", action="store_true",
        help="install the Git hook that syncs after this checkout updates main",
    )
    mode.add_argument("--hook", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--home", type=Path, default=Path.home(),
        help="home directory to configure (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    home = args.home.expanduser().absolute()
    try:
        if args.check or args.check_hooks:
            dirs = git_dirs()
            if dirs is not None and dirs[0] != dirs[1]:
                primary = checkouts()[0]
                script = primary / "scripts" / "sync_hosts.py"
                if not script.is_file():
                    raise SetupError(f"host sync is not available in stable clone {primary}")
                venv = primary / VENV_PYTHON
                python = str(venv) if os.access(venv, os.X_OK) else sys.executable
                print(f"Checking stable clone {primary}", flush=True)
                return subprocess.run(
                    [python, str(script), "--home", str(home),
                     "--check-hooks" if args.check_hooks else "--check"], cwd=primary,
                ).returncode
        if args.check_hooks:
            return check_hooks(home)
        if args.hook:
            return run_hook()
        if args.install_hooks:
            return install_hooks(home)
        return sync(home, args.check)
    except SetupError as error:
        print(f"sreestack: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
