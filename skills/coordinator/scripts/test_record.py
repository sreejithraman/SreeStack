import ast
import atexit
import contextlib
import copy
from datetime import datetime, timezone
import fcntl
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

import record
from record import check_chief_thread, chief_thread_id, gh_pr, observe
from render_dashboard import assess, content_name, decision_prompt, observation, orphans, quoted, render, revision, validate
from test_render_dashboard import GIT_ENV, Program, decision, example, now_line, work


_FALLBACK_CACHE = None


def _example_repo_template():
    global _FALLBACK_CACHE
    root = os.environ.get("_SREESTACK_TEST_CACHE")
    if not root:
        if _FALLBACK_CACHE is None:
            _FALLBACK_CACHE = tempfile.TemporaryDirectory()
            atexit.register(_FALLBACK_CACHE.cleanup)
        root = _FALLBACK_CACHE.name
    cache_dir = Path(root)
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / "coordinator-example-repo"
    with open(cache_dir / "coordinator-example-repo.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=cache_dir) as tmp:
                draft = Path(tmp) / "program"
                draft.mkdir()
                Program(draft).write(example(), "2026-11-02T17:00:00Z",
                                     git_config=("maintenance.auto=false", "gc.auto=0"))
                # Copies keep this setting, so their commits start no maintenance process either.
                Program(draft, init=False).git("config", "maintenance.auto", "false")
                draft.rename(target)
    return target


SCRIPT = Path(__file__).with_name("record.py")
FAKE = textwrap.dedent("""\
    import json, os, sys
    GH_PR_VIEW_ALLOWED = {
        "additions", "assignees", "author", "autoMergeRequest", "baseRefName", "baseRefOid", "body",
        "changedFiles", "closed", "closedAt", "closingIssuesReferences", "comments", "commits", "createdAt",
        "deletions", "files", "fullDatabaseId", "headRefName", "headRefOid", "headRepository",
        "headRepositoryOwner", "id", "isCrossRepository", "isDraft", "labels", "latestReviews",
        "maintainerCanModify", "mergeCommit", "mergeStateStatus", "mergeable", "mergedAt", "mergedBy",
        "milestone", "number", "potentialMergeCommit", "projectCards", "projectItems", "reactionGroups",
        "reviewDecision", "reviewRequests", "reviews", "state", "statusCheckRollup", "title", "updatedAt", "url",
    }
    fixtures = json.load(open(os.environ["RECORD_FIXTURES"]))
    if sys.argv[1:3] == ["api", "graphql"]:
        host = None
        variables = {}
        index = 3
        while index < len(sys.argv):
            arg = sys.argv[index]
            if arg == "--hostname":
                host = sys.argv[index + 1]
                index += 2
            elif arg in {"-f", "-F"}:
                key, value = sys.argv[index + 1].split("=", 1)
                variables[key] = value
                index += 2
            else:
                index += 1
        if not host or "query" not in variables or not {"owner", "name", "number"} <= set(variables):
            sys.exit("invalid graphql invocation: missing --hostname or required variables")
        url = f"https://{host}/{variables['owner']}/{variables['name']}/pull/{variables['number']}"
        if url not in fixtures["prs"]:
            sys.exit(f"{url} not found")
        print(json.dumps({"data": {"repository": {"pullRequest": fixtures["prs"][url]}}}))
        sys.exit(0)
    if sys.argv[1] == "pr":
        if "--json" in sys.argv:
            requested = sys.argv[sys.argv.index("--json") + 1].split(",")
            unknown = [field for field in requested if field not in GH_PR_VIEW_ALLOWED]
            if unknown:
                sys.exit(f'Unknown JSON field: "{unknown[0]}"')
        key = sys.argv[3]
        if key not in fixtures["prs"]:
            sys.exit(f"{key} not found")
        print(json.dumps(fixtures["prs"][key]))
        sys.exit(0)
    key = sys.argv[-1]
    if key not in fixtures["threads"]:
        sys.exit(f"{key} not found")
    print(json.dumps({"thread": fixtures["threads"][key], "messages": []}))
""")
FAKE_CODE = compile(FAKE, "fake-tool", "exec")
SESSION = "https://app.t3.codes/threads/env/thread%3A{}"


def changes(before, after, path=""):
    """Paths whose values differ, keyed by row ID inside lists of rows."""
    if isinstance(before, dict) and isinstance(after, dict):
        return {change for key in before.keys() | after.keys()
                for change in changes(before.get(key), after.get(key), f"{path}.{key}" if path else key)}
    if (isinstance(before, list) and isinstance(after, list) and all(isinstance(row, dict) and "id" in row for row in before + after)
            and before + after):
        old, new = {row["id"]: row for row in before}, {row["id"]: row for row in after}
        return {change for key in old.keys() | new.keys() for change in changes(old.get(key), new.get(key), f"{path}[{key}]")}
    return set() if before == after else {path}


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def ready(state):
    """W1 at readiness for Land, with nothing holding it."""
    row = work(state, "W1")
    row["state"] = "ready"
    for layer in row["layers"]:
        layer["status"] = "ready"
    state["waits"] = [wait for wait in state["waits"] if wait.get("work") != "W1"]
    for need in state["decisions"]:
        if need["status"] == "open":
            need["blocks"] = [entry for entry in need.get("blocks", []) if entry["id"] != "W1"]


def in_process(command, main, stdin=None):
    """Call main() as if command had started it, and return what that process would have."""
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "argv", command[1:] if command[0] == sys.executable else command), \
            mock.patch.object(sys, "stdin", io.StringIO(stdin or "")), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main() or 0
        except SystemExit as stop:
            code = stop.code or 0 if stop.code is None or isinstance(stop.code, int) else 1
            if isinstance(stop.code, str):
                print(stop.code, file=sys.stderr)
    return subprocess.CompletedProcess(command, code, out.getvalue(), err.getvalue())


def commit_id(folder):
    """HEAD's commit, read from its files so that asking starts no process."""
    head = (folder / ".git/HEAD").read_text().strip()
    ref = folder / ".git" / head.removeprefix("ref: ")
    if head.startswith("ref: ") and ref.is_file():
        return ref.read_text().strip()
    return subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


COMMITTED = {}


def at_head(folder, *args):
    """The output of a git command that only HEAD's commit decides, run once for each commit."""
    key = commit_id(folder), args
    if key not in COMMITTED:
        COMMITTED[key] = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout
    return COMMITTED[key]


class RecordCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        dest = Path(folder.name) / "program"
        shutil.copytree(_example_repo_template(), dest)
        self.program = Program(dest, init=False)
        self.state = example()
        self.bin = Path(folder.name) / "bin"
        self.bin.mkdir()
        for name in ("gh", "t3"):
            fake = self.bin / name
            fake.write_text(f"#!{sys.executable}\n{FAKE}")
            fake.chmod(0o755)
        self.fixtures = Path(folder.name) / "fixtures.json"
        self.serve()

    def serve(self, prs=None, threads=None):
        self.fixtures.write_text(json.dumps({"prs": prs or {}, "threads": threads or {}}))

    def run_record(self, *args, stdin=None, env=None, process=False):
        run_env = {**GIT_ENV, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "T3CODE_CLI_PATH": str(self.bin / "t3"),
                   "RECORD_FIXTURES": str(self.fixtures), **(env or {})}
        return self.cli([args[0], "--state", str(self.program.source), *args[1:]], stdin=stdin, env=run_env, process=process)

    def cli(self, argv, *, env=GIT_ENV, stdin=None, check=False, process=False):
        """Run record.py in exactly this environment.

        It runs in this process unless told otherwise, because an interpreter start costs far
        more than the command. Its git commands are always real.
        """
        command = [sys.executable, str(SCRIPT), *argv]
        if process:
            return subprocess.run(command, input=stdin or "", capture_output=True, text=True, check=check, env=env)
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(subprocess, "run", self.run_tool(subprocess.run)):
            result = in_process(command, lambda: record.main(argv), stdin)
        if check:
            result.check_returncode()
        return result

    def run_tool(self, run):
        """Answer gh and t3 from the script their executables hold, and pass every other command on."""
        def tool(command, **options):
            if command[0] not in (str(self.bin / "gh"), str(self.bin / "t3")):
                return run(command, **options)
            self.assertEqual({**options, "timeout": None}, {"capture_output": True, "text": True, "timeout": None})
            return in_process(command, lambda: exec(FAKE_CODE, {"__name__": "__main__"}))
        return tool

    def head(self):
        return json.loads(at_head(self.program.folder, "show", "HEAD:program.json"))

    def commits(self):
        return at_head(self.program.folder, "log", "--format=%s").splitlines()

    def event(self, *args, stdin=None, process=False):
        """Run an event that must succeed; return what it changed in the committed record."""
        before = self.head()
        result = self.run_record(*args, stdin=stdin, process=process)
        self.assertEqual(result.returncode, 0, result.stderr)
        after = self.head()
        self.assertEqual(json.loads(self.program.source.read_text()), after, "the working file is the commit")
        return changes(before, after), after, result

    def refused(self, *args, stdin=None, message=""):
        before = self.program.source.read_text(), commit_id(self.program.folder)
        result = self.run_record(*args, stdin=stdin)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertEqual((self.program.source.read_text(), commit_id(self.program.folder)), before, "a refusal changes nothing")
        return result

    def commit(self, change):
        change(self.state)
        self.program.write(self.state, "2026-11-02T17:30:00Z")


class EventTests(RecordCase):
    def test_private_inbox_does_not_require_site_publication(self):
        import inbox
        with mock.patch.object(inbox, "destination", return_value=inbox.Destination("box.demo.ts.net")):
            _, _, result = self.event("grant", "--hosting", "https://box.demo.ts.net:10443")
            self.assertIn("page: blocked", result.stdout)
            root = self.program.folder.parent
            folder = root / "project/record"
            shutil.copytree(self.program.folder, folder)
            with mock.patch.object(record, "programs_root", return_value=root), \
                    mock.patch("builtins.print"):
                self.assertEqual(record.Record(folder / "program.json").render(), "current")
        self.assertIn("private inbox", result.stdout)
        self.assertNotIn("Publish ", result.stdout)

    def test_start_stamps_the_clock_and_changes_only_its_row(self):
        earlier = datetime.now(timezone.utc).replace(microsecond=0)
        changed, after, result = self.event("start", "--work", "W4", "--owner", "Progress owner",
                                            "--session", SESSION.format("w4"))
        later = datetime.now(timezone.utc)
        self.assertEqual(changed, {"work[W4].state", "work[W4].owner", "work[W4].checkedAt"})
        row = work(after, "W4")
        self.assertEqual(row["state"], "building")
        self.assertEqual(row["owner"], {"name": "Progress owner", "session": SESSION.format("w4"), "start": "top-level",
                                        "route": "`t3_thread_send` to the coordinator"})
        self.assertTrue(row["checkedAt"].endswith("Z"))
        self.assertTrue(earlier <= utc(row["checkedAt"]) <= later, row["checkedAt"])
        self.assertEqual(self.commits()[0], "W4 start: Progress owner")
        self.assertIn("page: behind record", result.stdout)

    def test_no_command_takes_a_time_from_its_caller(self):
        for args in (("start", "--work", "W4", "--owner", "X", "--now", "2030-01-01T00:00:00Z"),
                     ("wait", "--on", "CI", "--event", "done", "--date", "2030-01-01T00:00:00Z")):
            with self.subTest(command=args[0]):
                self.assertEqual(self.run_record(*args).returncode, 2)
        report = self.program.folder / "reports" / "W1.md"
        report.parent.mkdir()
        report.write_text('```json\n{"outcome": "W1", "state": "in-review", "checkedAt": "2030-01-01T00:00:00Z"}\n```\n')
        self.refused("report", "--work", "W1", message="checkedAt is not a known field")

    def test_an_uncommitted_change_stops_the_command_with_its_diff(self):
        self.state["next"] = "Hand edit"
        self.program.write(self.state)
        result = self.refused("wait", "--on", "CI", "--event", "Checks finish", message="uncommitted change")
        self.assertIn('+  "next": "Hand edit"', result.stderr)

    def test_an_event_that_breaks_a_rule_writes_nothing(self):
        self.refused("start", "--work", "W0", "--owner", "X", message="W0 is landed")
        self.refused("start", "--work", "W1", "--owner", "X", message="already has owner")
        self.refused("answer", "--decision", "W6-D1", "--option", "9", "--source", "msg", message="no option 9")
        self.commit(lambda s: work(s, "W4").update(blockedBy=["W2"]))
        self.refused("start", "--work", "W4", "--owner", "X", message="blocked by W2")

    def test_start_keeps_a_recorded_owner_and_refuses_another_without_replace(self):
        self.commit(lambda s: work(s, "W4").update(owner={"name": "Progress owner", "start": "top-level", "route": "r",
                                                          "resources": "Preview on port 8100", "handled": ["msg 1"],
                                                          "seen": {"state": "idle", "at": "2026-11-02T16:00:00Z"}}))
        self.refused("start", "--work", "W4", "--owner", "Someone else", message="already has owner Progress owner")
        _, after, _ = self.event("start", "--work", "W4", "--owner", "Progress owner", "--session", SESSION.format("w4"))
        self.assertEqual({key: work(after, "W4")["owner"].get(key) for key in ("resources", "handled", "session")},
                         {"resources": "Preview on port 8100", "handled": ["msg 1"], "session": SESSION.format("w4")})
        self.assertNotIn("seen", work(after, "W4")["owner"], "a new session has not been read")

    def test_a_failed_render_after_the_commit_says_the_record_changed(self):
        page = self.program.folder / "command-center.html"
        page.mkdir()
        result = self.run_record("wait", "--on", "CI", "--event", "Done")
        self.assertEqual(self.commits()[0], "wait: CI")
        self.assertIn("page: render failed after the record was saved", result.stdout)
        self.assertNotIn("refused", result.stderr)

    def test_start_drops_satisfied_edges_and_defaults_the_route_by_mode(self):
        self.commit(lambda s: work(s, "W4").update(blockedBy=["W0"]))
        changed, after, result = self.event("start", "--work", "W4", "--owner", "Helper", "--mode", "delegated")
        self.assertNotIn("blockedBy", work(after, "W4"))
        self.assertIn("work[W4].blockedBy", changed)
        self.assertEqual(work(after, "W4")["owner"]["route"], "End its turn with the report; the coordinator watches its PR")
        self.assertIn("dropped satisfied blockedBy W0", result.stdout)

    def test_answer_and_resolve_pick_the_status_from_who_answered(self):
        changed, after, _ = self.event("answer", "--decision", "W6-D1", "--option", "1", "--source", "User message 18:02")
        self.assertEqual(changed, {"decisions[W6-D1].status", "decisions[W6-D1].answer", "decisions[W6-D1].answerSource",
                                   "decisions[W6-D1].applied"})
        self.assertEqual((decision(after, "W6-D1")["status"], decision(after, "W6-D1")["answerSource"]),
                         ("answered", "User message 18:02"))
        self.assertEqual(self.commits()[0], "W6-D1 answered")
        open_need = next(row for row in after["decisions"] if row["status"] == "open")
        _, after, _ = self.event("resolve", "--decision", open_need["id"], "--text", "Keep it", "--basis", "The brief settles it")
        resolved = decision(after, open_need["id"])
        self.assertEqual((resolved["status"], resolved["basis"]), ("resolved", "The brief settles it"))
        self.assertNotIn("answerSource", resolved)
        self.refused("resolve", "--decision", open_need["id"], "--text", "Again", "--basis", "b", message="only an untriaged or open decision")

    def test_a_user_answer_over_the_coordinators_call_keeps_the_call_in_its_rationale(self):
        resolved = next(row for row in self.state["decisions"] if row["status"] == "resolved")
        _, after, _ = self.event("answer", "--decision", resolved["id"], "--text", "Do the other thing", "--source", "msg 9")
        row = decision(after, resolved["id"])
        self.assertEqual((row["status"], row["answer"]), ("answered", "Do the other thing"))
        self.assertNotIn("basis", row)
        self.assertIn(resolved["answer"], row["rationale"])
        self.assertIn(resolved["basis"], row["rationale"])

    def test_a_pasted_choice_counts_only_at_its_current_revision(self):
        need = decision(self.state, "W6-D1")
        prompt = (f'Decision "W6-D1" (revision {revision(need)}) in "{self.state["title"]}"\n'
                  f'Question: "{need["question"]}"\nI choose option 2: "{need["options"][1]["label"]}"\n')
        stale = prompt.replace(revision(need), "0000000000")
        self.refused("answer", "--pasted", "--source", "msg", stdin=stale, message="ask again: W6-D1")
        changed, after, _ = self.event("answer", "--pasted", "--source", "User message 18:05", stdin=prompt)
        self.assertEqual(decision(after, "W6-D1")["answer"], need["options"][1]["label"])
        self.assertEqual(changed, {"decisions[W6-D1].status", "decisions[W6-D1].answer", "decisions[W6-D1].answerSource",
                                   "decisions[W6-D1].applied"})

    def test_a_page_prompt_round_trips_a_label_the_page_reflows(self):
        self.commit(lambda s: decision(s, "W6-D1")["options"][1].update(label="Keep  links\nvisible"))
        need = decision(self.state, "W6-D1")
        prompt = decision_prompt(need, self.state, f'I choose option 2: {quoted(need["options"][1]["label"])}')
        _, after, _ = self.event("answer", "--pasted", "--source", "msg", stdin=prompt)
        self.assertEqual(decision(after, "W6-D1")["answer"], "Keep  links\nvisible", "the recorded option, not the pasted text")

    def test_a_pasted_batch_records_the_lines_that_match_and_asks_again_about_the_rest(self):
        quick = [row for row in self.state["decisions"] if row["status"] == "open" and row.get("options")][:2]
        self.assertEqual(len(quick), 2)
        lines = [f'Decisions in "{self.state["title"]}"']
        for index, row in enumerate(quick):
            digest = revision(row) if index == 0 else "0000000000"
            lines.append(f'Decision "{row["id"]}" (revision {digest}): I choose option 1: "{row["options"][0]["label"]}"')
        result = self.run_record("answer", "--pasted", "--source", "msg", stdin="\n".join(lines))
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"ask again: {quick[1]['id']}", result.stdout)
        self.assertEqual([row["status"] for row in (decision(self.head(), row["id"]) for row in quick)], ["answered", "open"])

    def test_wait_adds_and_clears_one_entry(self):
        changed, after, _ = self.event("wait", "--on", "PR 44 review", "--event", "Review posts", "--work", "W1")
        self.assertEqual(changed, {"waits"})
        self.assertEqual(after["waits"][-1]["on"], "PR 44 review")
        changed, after, _ = self.event("wait", "--clear", "--on", "PR 44 review", "--work", "W1")
        self.assertEqual(after["waits"], self.state["waits"])
        self.refused("wait", "--clear", "--on", "Nothing", message="no wait")

    def test_next_rides_along_with_any_event(self):
        changed, after, _ = self.event("wait", "--on", "CI", "--event", "Done", "--next", "Check CI")
        self.assertEqual(changed, {"waits", "next"})
        self.assertEqual(after["next"], "Check CI")
        self.refused("wait", "--on", "CI2", "--event", "Done", "--next", "x" * 281, message="at most 280 characters")
        self.refused("wait", "--on", "CI2", "--event", "Done", "--next", "Line 1\nLine 2", message="one short line")


class ReportTests(RecordCase):
    def test_a_shown_image_is_copied_into_the_program_and_committed_with_the_report(self):
        shot = self.program.folder.parent / "owner-screenshot.PNG"
        shot.write_bytes(b"\x89PNG history")
        name = content_name(shot.read_bytes(), ".PNG")
        self.write_report({"outcome": "W1", "state": "in-review", "shown": [
            {"label": "History view", "url": "https://example.com/previews/history", "image": str(shot)}]})
        changed, after, result = self.event("report", "--work", "W1")
        self.assertEqual(work(after, "W1")["results"], [{"label": "History view", "url": "https://example.com/previews/history", "image": name}])
        self.assertEqual((self.program.folder / name).read_bytes(), shot.read_bytes())
        tracked = subprocess.run(["git", "-C", str(self.program.folder), "show", "--name-only", "--format=", "HEAD"],
                                 capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(sorted(tracked), sorted([name, "program.json"]))
        self.assertIn(f"with {name} from beside it", result.stdout, "the page serves the committed copy itself")
        self.assertEqual([path.name for path in (self.program.folder / "files").iterdir()], [name.removeprefix("files/")])

    def test_a_failed_report_commit_leaves_no_image_and_a_retry_records_it(self):
        shot = self.program.folder.parent / "owner-screenshot.png"
        shot.write_bytes(b"\x89PNG history")
        name = content_name(shot.read_bytes(), ".png")
        self.write_report({"outcome": "W1", "state": "in-review", "shown": [
            {"label": "History view", "url": "https://example.com/previews/history", "image": str(shot)}]})
        hook = self.program.folder / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        before, record = self.commits(), self.program.source.read_text()
        self.assertEqual(self.run_record("report", "--work", "W1").returncode, 1)
        self.assertEqual((self.commits(), self.program.source.read_text()), (before, record))
        self.assertEqual(list((self.program.folder / "files").iterdir()), [])
        status = subprocess.run(["git", "-C", str(self.program.folder), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertNotIn("files/", status)
        hook.unlink()
        self.event("report", "--work", "W1")
        self.assertEqual((self.program.folder / name).read_bytes(), b"\x89PNG history")

    def test_a_report_never_overwrites_an_edited_image(self):
        shot = self.program.folder.parent / "owner-screenshot.png"
        shot.write_bytes(b"\x89PNG history")
        edited = self.program.folder / content_name(shot.read_bytes(), ".png")
        edited.parent.mkdir()
        edited.write_bytes(b"\x89PNG edited by hand")
        subprocess.run(["git", "-C", str(self.program.folder), "add", "files"], check=True)
        self.write_report({"outcome": "W1", "state": "in-review", "shown": [
            {"label": "History view", "url": "https://example.com/previews/history", "image": str(shot)}]})
        before, record = self.commits(), self.program.source.read_text()
        result = self.run_record("report", "--work", "W1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not hold the bytes its name records", result.stderr)
        self.assertEqual((self.commits(), self.program.source.read_text()), (before, record))
        self.assertEqual(edited.read_bytes(), b"\x89PNG edited by hand")
        staged = subprocess.run(["git", "-C", str(self.program.folder), "diff", "--cached", "--name-only"],
                                capture_output=True, text=True).stdout.split()
        self.assertEqual(staged, [edited.relative_to(self.program.folder).as_posix()], "a refusal leaves the index alone")

    def test_a_shown_image_must_be_an_absolute_picture_path(self):
        before = self.commits()
        for image in ("owner-screenshot.png", "/tmp/notes.txt", "/nonexistent/shot.png"):
            self.write_report({"outcome": "W1", "state": "in-review",
                               "shown": [{"label": "View", "url": "https://example.com/v", "image": image}]})
            with self.subTest(image=image):
                result = self.run_record("report", "--work", "W1")
                self.assertEqual(result.returncode, 1)
                self.assertIn("refused:", result.stderr)
        self.assertEqual(self.commits(), before)
        self.assertFalse((self.program.folder / "files").exists())

    def write_report(self, block, prose="Prose for people below the block.\n"):
        path = self.program.folder / "reports" / "W1.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"```json\n{json.dumps(block, indent=2)}\n```\n\n{prose}")

    def test_delayed_followup_tracks_reply_without_reopening_finished_work(self):
        at = "2026-11-15T12:30:00Z"
        support = {"id": "W1", "title": "Investigate", "repo": "example/app",
                   "kind": "support", "state": "done", "checkedAt": at,
                   "owner": {"name": "Support owner", "session": SESSION.format("W1"),
                             "start": "delegated", "route": "Return to coordinator"}}
        for end, row in (("scrapped", outcome("W1", "ready")), ("done", support), ("landed", outcome("W1", "landed"))):
            with self.subTest(state=end):
                self.program.write(program([row]), at)
                if end == "scrapped":
                    self.event("work", "--id", "W1", "--scrap")
                finished = self.head()["work"]
                self.write_report({"outcome": "W1", "state": "building"})
                self.refused("report", "--work", "W1", message=f"W1 is already {end}")
                self.write_report({
                    "outcome": "W1", "state": "building" if end == "done" else "ready",
                    "layers": [], "blocked": "Old blocker", "waits": [{"on": "CI", "event": "green"}],
                    "asks": [{"id": "W1-D9", "question": "Retry?"}],
                    "followups": [{"id": "W1-F1", "text": "Retry flake", "thread": "PRRT_1"}],
                })
                _, reported, _ = self.event("report", "--work", "W1")
                self.assertEqual(reported["work"], finished)
                self.assertFalse(reported["decisions"])
                self.assertFalse(reported.get("waits"))
                _, routed, _ = self.event("discovery", "--id", "W1-F1", "--route", "Issue #42")
                tasks = assess(routed, at, {})["runnable"]
                self.assertEqual([(task["kind"], task["id"]) for task in tasks],
                                 [("send deferred reply", "W1-F1")])
                _, sent, _ = self.event("discovery", "--id", "W1-F1", "--reply-sent")
                _, replayed, _ = self.event("report", "--work", "W1")
                for state in (sent, replayed):
                    self.assertEqual(state["work"], finished)
                    self.assertEqual(len(state["discoveries"]), 1)
                    self.assertEqual(assess(state, at, {})["verdict"], "done")

    def test_the_report_block_replaces_only_the_fields_it_names(self):
        layers = copy.deepcopy(work(self.state, "W1")["layers"])
        layers[1] |= {"status": "ready", "head": "c0ffee1"}
        layers[0]["status"] = "ready"
        self.write_report({
            "outcome": "W1", "state": "ready", "layers": layers,
            "proof": [{"assertion": "Interrupted export resumes once", "verdict": "pass", "url": "https://example.com/run/8"},
                      {"assertion": "Burst timing", "verdict": "untested"}],
            "asks": [{"id": "W1-D9", "question": "Ship the burst fix later?", "phase": "landing",
                      "options": [{"label": "Later", "effect": "Lands now", "recommended": True},
                                  {"label": "Now", "effect": "Waits a day"}], "weight": "quick"}],
            "waits": [{"on": "PR 44 checks", "event": "Required checks finish"}],
        })
        earlier = datetime.now(timezone.utc).replace(microsecond=0)
        changed, after, result = self.event("report", "--work", "W1")
        self.assertEqual(changed, {"work[W1].state", "work[W1].layers[W1-L2].status", "work[W1].layers[W1-L2].head",
                                   "work[W1].evidence", "work[W1].acceptance",
                                   "work[W1].checkedAt", "decisions[W1-D9]"})
        row = work(after, "W1")
        self.assertEqual(row["evidence"], [{"label": "Interrupted export resumes once", "url": "https://example.com/run/8"}])
        self.assertEqual(row["acceptance"], "untested: Burst timing")
        need = decision(after, "W1-D9")
        self.assertEqual((need["status"], need["source"], need["blocks"]), ("untriaged", "reports/W1.md", [{"id": "W1", "phase": "landing"}]))
        self.assertTrue(earlier <= utc(need["date"]) <= datetime.now(timezone.utc))
        self.assertEqual(after["waits"], self.state["waits"], "a wait the owner still reports keeps its first date")
        self.assertEqual(self.commits()[0], "W1 report: ready, asks W1-D9")
        self.assertIn("triage W1-D9", result.stdout)

    def test_a_report_without_waits_keeps_them_and_an_empty_list_clears_them(self):
        self.write_report({"outcome": "W1", "state": "in-review"})
        changed, after, _ = self.event("report", "--work", "W1")
        self.assertEqual(changed, {"work[W1].checkedAt"})
        self.write_report({"outcome": "W1", "state": "in-review", "waits": []})
        _, after, _ = self.event("report", "--work", "W1")
        self.assertNotIn("waits", after)

    def test_a_report_leaves_merges_to_the_forge(self):
        layers = copy.deepcopy(work(self.state, "W1")["layers"])
        layers[1]["status"] = "merged"
        self.write_report({"outcome": "W1", "state": "in-review", "layers": layers})
        self.refused("report", "--work", "W1", message="report layer W1-L2 claims merged")

    def test_a_report_cannot_rewrite_a_merged_layer(self):
        self.commit(lambda s: work(s, "W1")["layers"][0].update(status="merged"))
        layers = copy.deepcopy(work(self.state, "W1")["layers"])
        layers[0] |= {"url": "https://example.com/exports/pull/999", "head": "fffffff"}
        self.write_report({"outcome": "W1", "state": "in-review", "layers": layers})
        self.refused("report", "--work", "W1", message="W1-L1 must repeat its merged record unchanged")
        self.write_report({"outcome": "W1", "state": "in-review", "layers": layers[1:]})
        self.refused("report", "--work", "W1", message="W1-L1 must repeat its merged record unchanged")

    def test_a_malformed_report_is_refused(self):
        self.refused("report", "--work", "W1", message="cannot read")
        self.write_report({"outcome": "W1", "state": "in-review"}, prose="")
        path = self.program.folder / "reports" / "W1.md"
        path.write_text("Prose first.\n\n" + path.read_text())
        self.refused("report", "--work", "W1", message="must start with a ```json block")
        for block, message in (({"outcome": "W2", "state": "building"}, "names outcome 'W2'"),
                               ({"outcome": "W1", "state": "blocked"}, "report state must be one of"),
                               ({"outcome": "W1", "state": "in-review", "proof": [{"assertion": "x", "verdict": "ok"}]}, "verdict"),
                               ({"outcome": "W1", "state": "landed"}, "cannot record landed"),
                               ({"outcome": "W1", "state": "in-review", "waits": [{"on": "CI"}]}, "waits[0].event must be")):
            self.write_report(block)
            with self.subTest(message=message):
                self.refused("report", "--work", "W1", message=message)


class LandingTests(RecordCase):
    def test_release_records_the_set_at_its_recorded_heads(self):
        self.commit(ready)
        changed, after, result = self.event("land", "--work", "W1")
        self.assertEqual(changed, {"landings[L2]"})
        landing = after["landings"][-1]
        self.assertEqual({key: landing[key] for key in ("lander", "target", "work", "state", "chief")},
                         {"lander": "Retry owner", "target": "main", "work": ["W1"], "state": "released",
                          "chief": self.state["chief"]})
        self.assertEqual(landing["prs"], [{"url": layer["url"], "head": layer["head"], "base": layer["base"]}
                                          for layer in work(after, "W1")["layers"]])
        self.assertIn("resume Retry owner with landing L2", result.stdout)
        self.refused("land", "--work", "W1", message="already has pending landing L2")
        self.refused("land", "--landing", "L2", "--to", "withdrawn", message="needs --note")
        self.refused("land", "--landing", "L2", "--to", "withdrawn", "--note", "Head moved",
                     message="move it to --to cancelling first")
        self.event("land", "--landing", "L2", "--to", "cancelling", "--note", "Head moved")
        self.serve(prs={
            layer["url"]: {"state": "OPEN", "isDraft": False, "headRefOid": layer["head"], "baseRefName": layer["base"],
                           "autoMergeRequest": None, "isInMergeQueue": False}
            for layer in work(after, "W1")["layers"]
        })
        _, after, _ = self.event("land", "--landing", "L2", "--to", "withdrawn", "--note", "Head moved")
        self.assertEqual(after["landings"][-1]["state"], "withdrawn")

    def test_release_refuses_work_that_is_not_ready(self):
        self.refused("land", "--work", "W1", message="W1 is not ready to land")

    def test_landed_needs_the_forge_to_show_every_pr_merged(self):
        self.commit(ready)
        self.event("land", "--work", "W1")
        urls = [layer["url"] for layer in work(self.state, "W1")["layers"]]
        self.serve(prs={urls[0]: {"state": "MERGED"}, urls[1]: {"state": "OPEN"}})
        self.refused("land", "--landing", "L2", "--to", "landed", message="not merged on the forge")
        self.serve(prs={url: {"state": "MERGED"} for url in urls})
        _, after, _ = self.event("land", "--landing", "L2", "--to", "landed")
        self.assertEqual((work(after, "W1")["state"], after["landings"][-1]["state"]), ("landed", "landed"))


    def test_release_refuses_a_layer_stacked_on_unreleased_work(self):
        def stacked(state):
            ready(state)
            work(state, "W1")["layers"][1]["status"] = "open"
            work(state, "W1")["state"] = "in-review"
            row = work(state, "W4")
            row.update(state="ready", finishLine="land", owner=copy.deepcopy(work(state, "W1")["owner"]),
                       layers=[{"id": "W4-L1", "branch": "progress", "status": "ready", "url": "https://example.com/exports/pull/50",
                                "head": "abc1234", "base": "export-retry-cancel", "stackedOn": "W1-L2"}])
        self.commit(stacked)
        self.refused("land", "--work", "W4", "--target", "main", message="W4-L1 stacks on unmerged W1-L2 (W1)")

    def test_a_landing_whose_prs_merge_in_separate_runs_lands(self):
        def two(state):
            ready(state)
            row = work(state, "W4")
            row.update(state="ready", finishLine="land", owner={"name": "Progress owner", "start": "top-level", "route": "r"},
                       layers=[{"id": "W4-L1", "branch": "progress", "status": "ready", "url": "https://example.com/exports/pull/50",
                                "head": "abc1234", "base": "main"}])
        self.commit(two)
        self.event("land", "--work", "W1", "--work", "W4", "--lander", "Chief")
        w1 = {layer["url"]: layer for layer in work(self.state, "W1")["layers"]}
        merged = {url: {"state": "MERGED", "headRefOid": layer["head"], "baseRefName": layer["base"]} for url, layer in w1.items()}
        self.serve(prs=merged | {"https://example.com/exports/pull/50": {"state": "OPEN", "headRefOid": "abc1234", "baseRefName": "main"}})
        _, after, _ = self.event("status")
        self.assertEqual((work(after, "W1")["state"], after["landings"][-1]["state"]), ("landed", "released"))
        self.serve(prs={"https://example.com/exports/pull/50": {"state": "MERGED", "headRefOid": "abc1234", "baseRefName": "main"}})
        _, after, _ = self.event("status")
        self.assertEqual((work(after, "W4")["state"], after["landings"][-1]["state"]), ("landed", "landed"))


class StatusTests(RecordCase):
    def test_incompatible_recovery_never_commits(self):
        def attempt(kind, number):
            return self.run_record("failure", "--work", "W1", "--incident", kind,
                                   "--kind", kind, "--event", str(number))

        with mock.patch("engine.run_engine", return_value="retry-safe-read"):
            for number in (1, 2):
                self.assertEqual(attempt("provider", number).returncode, 0)
            before = self.commits()
            for kind in ("approval", "unknown-owner", "provider"):
                self.assertIn("incompatible recovery", attempt(kind, 3).stderr)
                self.assertEqual(self.commits(), before)

    @unittest.skipUnless(shutil.which("blood"), "Blood compiler required")
    def test_failure_history_survives_replays_and_resolution(self):
        def fail(event):
            result = self.run_record("failure", "--work", "W1", "--incident", "build",
                                     "--kind", "provider", "--event", event, "--next", "Retry read")
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout

        self.assertIn("retry-safe-read", fail("a"))
        self.run_record("status", "--next", "Wait for approval")
        self.assertIn("unchanged", fail("a"))
        self.assertEqual(self.head()["next"], "Wait for approval")
        self.assertIn("retry-safe-read", fail("b"))
        self.assertIn("escalate", fail("c"))
        self.assertIn("escalate", self.run_record("status", "--brief").stdout)
        closed = self.run_record("failure", "--work", "W1", "--incident", "build", "--resolve")
        self.assertEqual(closed.returncode, 0, closed.stderr)
        self.assertIn("unchanged", fail("c"))
        self.assertNotIn("escalate", self.run_record("status", "--json").stdout)

    @unittest.skipUnless(shutil.which("blood"), "Blood compiler required")
    def test_brief_has_no_baseline_before_a_passing_turn(self):
        result = self.run_record("status", "--brief", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertIsNone(data["changed"])
        self.assertTrue(data["shadow"]["matches"])

    def test_the_page_shows_the_verdict_and_counts_status_prints(self):
        self.serve(threads={"w1": {"status": "idle"}, "w2": {"status": "running"}, "w5": {"status": "idle"},
                            "w6": {"status": "idle"}})
        result = self.run_record("status", "--json")
        found = json.loads(result.stdout)
        page = (self.program.folder / "command-center.next.html").read_text()
        self.assertIn(f'class="health card {found["verdict"]}"', page)
        counts = {"running": len(found["working"])} | {
            key: sum(entry["kind"] == kind for entry in found["runnable"])
            for key, kind in (("idle", "idle owner"), ("start", "start"), ("land", "release"))}
        self.assertEqual(counts, {"running": 1, "idle": 2, "start": 0, "land": 0})
        for key, count in counts.items():
            self.assertIn(f'<dd data-count="{key}">{count}</dd>', page)

    def test_failed_shadow_does_not_commit_refresh(self):
        before = self.commits()
        with mock.patch("engine.run_engine", side_effect=ValueError("engine unavailable")):
            result = self.run_record("status", "--shadow", "--next", "New action")
        self.assertIn("engine unavailable", result.stderr)
        self.assertEqual(self.commits(), before)

    def test_status_records_forge_facts_and_checks_only_what_it_read(self):
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={w1[0]["url"]: {"state": "OPEN", "isDraft": False, "headRefOid": "4d1c9e2" + "0" * 33, "baseRefName": "main"},
                        w1[1]["url"]: {"state": "OPEN", "isDraft": False, "headRefOid": "feed123" + "0" * 33,
                                       "baseRefName": "export-retry-queue"}})
        changed, after, result = self.event("status")
        changed = {path for path in changed if ".owner.seen." not in path}
        self.assertEqual(changed, {"work[W1].layers[W1-L2].head"}, "a row whose thread read failed keeps its checked time")
        self.assertEqual([layer["head"] for layer in work(after, "W1")["layers"]], ["4d1c9e2", "feed123" + "0" * 33])
        self.assertIn("W1: W1-L2 head moved to feed123", result.stdout)
        self.assertTrue(self.commits()[0].startswith("status: W1: W1-L2 head moved"))

    def test_status_records_each_owner_thread_as_running_idle_or_unknown(self):
        self.serve(threads={"w1": {"status": "idle"}, "w2": {"status": "running"}, "w6": {"status": "waiting"}})
        changed, after, _ = self.event("status", process=True)
        seen = {row["id"]: row["owner"].get("seen") for row in after["work"] if "owner" in row}
        at = seen["W1"]["at"]
        self.assertEqual(seen, {"W1": {"state": "idle", "at": at}, "W2": {"state": "running", "at": at},
                                "W5": {"state": "unknown", "at": at}, "W6": {"state": "running", "at": at},
                                "W3": None, "W0": work(self.state, "W0")["owner"].get("seen")})
        self.assertNotEqual(at, work(self.state, "W1")["owner"]["seen"]["at"])
        self.assertIn("work[W2].checkedAt", changed, "a read thread checks its row")
        self.assertNotIn("work[W5].checkedAt", changed, "a failed read leaves its checked time")
        unreadable = {"state": "unknown", "at": "2026-11-02T16:00:00Z"}
        self.commit(lambda state: work(state, "W5")["owner"].update(seen=unreadable))
        _, again, _ = self.event("status")
        self.assertEqual(work(again, "W5")["owner"]["seen"], unreadable, "a thread still unreadable keeps when it became so")

    def test_a_moved_head_takes_ready_work_back_to_review(self):
        self.commit(ready)
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={w1[0]["url"]: {"state": "OPEN", "headRefOid": "4d1c9e2" + "0" * 33, "baseRefName": "main"},
                        w1[1]["url"]: {"state": "OPEN", "headRefOid": "0123456" + "0" * 33, "baseRefName": "export-retry-queue"}})
        _, after, result = self.event("status")
        self.assertEqual(work(after, "W1")["state"], "in-review")
        self.assertEqual([layer["status"] for layer in work(after, "W1")["layers"]], ["ready", "open"])
        self.assertIn("W1: ready -> in-review", result.stdout)

    def test_a_retargeted_base_takes_ready_work_back_to_review_and_flags_its_release(self):
        self.commit(ready)
        self.event("land", "--work", "W1")
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={w1[0]["url"]: {"state": "OPEN", "headRefOid": w1[0]["head"], "baseRefName": "release"},
                        w1[1]["url"]: {"state": "OPEN", "headRefOid": w1[1]["head"], "baseRefName": w1[1]["base"]}})
        _, after, result = self.event("status")
        self.assertEqual((work(after, "W1")["state"], work(after, "W1")["layers"][0]["base"]), ("in-review", "release"))
        self.assertIn("W1-L1 base moved to release", result.stdout)
        self.assertIn("L2: a released head or base moved; move it to --to cancelling before notifying", result.stdout)

    def test_related_forge_facts_apply_whatever_the_row_order(self):
        def stack(order):
            state = example()
            parent = {"id": "P", "title": "Parent", "repo": "example/exports", "kind": "outcome", "finishLine": "land",
                      "state": "in-review", "owner": {"name": "Stack owner", "start": "top-level", "route": "r"},
                      "layers": [{"id": "P-L1", "branch": "parent", "status": "open", "url": "https://example.com/pull/1",
                                  "head": "aaaaaaa", "base": "main"}], "checkedAt": "2026-11-02T17:00:00Z"}
            child = copy.deepcopy(parent) | {"id": "C", "title": "Child"}
            child["layers"] = [{"id": "C-L1", "branch": "child", "status": "open", "url": "https://example.com/pull/2",
                                "head": "bbbbbbb", "base": "parent", "stackedOn": "P-L1"}]
            state["work"] += [parent, child] if order == "PC" else [child, parent]
            return validate(state)
        forge = {"https://example.com/pull/1": {"state": "CLOSED", "headRefOid": "aaaaaaa", "baseRefName": "main"},
                 "https://example.com/pull/2": {"state": "MERGED", "headRefOid": "bbbbbbb", "baseRefName": "parent"}}
        results = []
        for order in ("PC", "CP"):
            state = stack(order)
            observe(state, "2026-11-15T17:00:00Z", lambda url: forge.get(url) or {"state": "OPEN"}, {})
            results.append({row["id"]: (row["state"], row["layers"][0]["status"]) for row in state["work"] if row["id"] in "PC"})
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], {"P": ("in-review", "closed"), "C": ("landed", "merged")})

    def test_a_first_recorded_head_needs_readiness_again(self):
        def headless(state):
            ready(state)
            for layer in work(state, "W1")["layers"]:
                layer.pop("head")
        self.commit(headless)
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={layer["url"]: {"state": "OPEN", "headRefOid": "b" * 40, "baseRefName": layer["base"]} for layer in w1})
        _, after, result = self.event("status")
        self.assertEqual(work(after, "W1")["state"], "in-review")
        self.assertNotIn("release: W1", result.stdout)

    def test_readiness_lapses_even_when_the_moved_facts_need_a_hand(self):
        def retarget(state):
            ready(state)
            work(state, "W4").update(state="in-review", finishLine="land", owner=copy.deepcopy(work(state, "W1")["owner"]),
                                     layers=[{"id": "W4-L1", "branch": "feature-b", "status": "open",
                                              "url": "https://example.com/exports/pull/50", "head": "abc1234", "base": "main"}])
        self.commit(retarget)
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={w1[0]["url"]: {"state": "OPEN", "headRefOid": w1[0]["head"], "baseRefName": "feature-b"},
                        w1[1]["url"]: {"state": "OPEN", "headRefOid": w1[1]["head"], "baseRefName": w1[1]["base"]},
                        "https://example.com/exports/pull/50": {"state": "OPEN", "headRefOid": "abc1234", "baseRefName": "main"}})
        _, after, result = self.event("status")
        self.assertEqual((work(after, "W1")["state"], work(after, "W1")["layers"][0]["base"]), ("in-review", "main"))
        self.assertIn("W1: recorded that its readiness lapsed from the forge; settle by hand", result.stdout)
        self.assertNotIn("release: W1", result.stdout)
        self.refused("land", "--work", "W1", message="W1 is not ready to land")

    def test_readiness_lapses_when_a_ready_base_closes_under_its_dependent(self):
        self.commit(ready)
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={layer["url"]: {"state": "CLOSED", "headRefOid": layer["head"], "baseRefName": layer["base"]} for layer in w1})
        _, after, result = self.event("status")
        self.assertEqual(work(after, "W1")["state"], "in-review")
        self.assertIn("W1: recorded that its readiness lapsed from the forge; settle by hand", result.stdout)
        self.assertNotIn("release: W1", result.stdout)

    def test_an_owner_state_is_recorded_even_when_forge_facts_are_held_back(self):
        self.commit(ready)
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={layer["url"]: {"state": "CLOSED", "headRefOid": layer["head"], "baseRefName": layer["base"]} for layer in w1},
                   threads={"w1": {"status": "running"}, "w2": {"status": "running"}})
        result = self.run_record("status", "--json")
        found = json.loads(result.stdout)
        self.assertIn("W1: recorded that its readiness lapsed", result.stderr)
        self.assertEqual(work(self.head(), "W1")["owner"]["seen"]["state"], "running")
        page = (self.program.folder / "command-center.next.html").read_text()
        self.assertIn(f'<dd data-count="running">{len(found["working"])}</dd>', page)
        self.assertIn(f'class="health card {found["verdict"]}"', page)

    def test_readiness_lapses_for_a_closed_draft_under_its_dependent(self):
        def drafted(state):
            ready(state)
            row = work(state, "W1")
            row["finishLine"] = "pr-draft"
            for layer in row["layers"]:
                layer["status"] = "draft"
        self.commit(drafted)
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={layer["url"]: {"state": "CLOSED", "headRefOid": layer["head"], "baseRefName": layer["base"]} for layer in w1})
        _, after, result = self.event("status")
        self.assertEqual(work(after, "W1")["state"], "in-review")
        self.assertIn("W1: recorded that its readiness lapsed", result.stdout)

    def test_a_rejected_change_holds_back_only_its_own_row(self):
        def program(order):
            state = example()
            held = []
            for identity in ("A", "C"):
                row = {"id": identity, "title": identity, "repo": "example/exports", "kind": "outcome", "finishLine": "land",
                       "state": "ready", "owner": {"name": f"Owner {identity}", "start": "top-level", "route": "r"},
                       "layers": [{"id": f"{identity}-L1", "branch": identity, "status": "ready", "url": f"https://example.com/pull/{identity}",
                                   "head": "aaaaaaa", "base": "main"}], "checkedAt": "2026-11-02T17:00:00Z"}
                held.append(row)
                state["decisions"].append({"id": f"{identity}-D1", "question": "Hold?", "date": "2026-11-02", "source": "msg",
                                           "status": "open", "blocks": [{"id": identity, "phase": "landing"}]})
            state["work"] += held if order == "AC" else held[::-1]
            return validate(state)
        forge = {"https://example.com/pull/A": {"state": "MERGED", "headRefOid": "a" * 40, "baseRefName": "main"},
                 "https://example.com/pull/C": {"state": "MERGED", "headRefOid": "a" * 40, "baseRefName": "main"},
                 "https://example.com/exports/pull/44": {"state": "OPEN", "headRefOid": "c" * 40, "baseRefName": "export-retry-queue"}}
        outcomes = []
        for order in ("AC", "CA"):
            state = program(order)
            notes = observe(state, "2026-11-15T17:00:00Z", lambda url: forge.get(url) or {"state": "OPEN", "headRefOid": "4d1c9e2"}, {})
            rows = {row["id"]: (row["state"], row["layers"][0]["status"], row["layers"][-1].get("head")) for row in state["work"]
                    if row["id"] in {"A", "C", "W1"}}
            blamed = sorted(note.split(":")[0] for note in notes if "settle by hand" in note)
            outcomes.append((rows, blamed))
        self.assertEqual(outcomes[0], outcomes[1])
        rows, blamed = outcomes[0]
        self.assertEqual(blamed, ["A", "C"])
        self.assertEqual((rows["A"][:2], rows["C"][:2]), (("ready", "merged"), ("ready", "merged")))
        self.assertEqual(rows["W1"][2], "c" * 40, "an unrelated row keeps its forge facts")

    def test_merged_layers_land_the_outcome_and_its_release(self):
        self.commit(ready)
        self.event("land", "--work", "W1")
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={layer["url"]: {"state": "MERGED", "headRefOid": layer["head"] + "0" * 33, "baseRefName": layer["base"]}
                        for layer in w1})
        _, after, result = self.event("status")
        self.assertEqual((work(after, "W1")["state"], after["landings"][-1]["state"]), ("landed", "landed"))
        self.assertIn("L2: landed", result.stdout)

    def test_a_forge_fact_the_rules_reject_waits_for_the_coordinator(self):
        def merged_with_open_need(state):
            ready(state)
            state["decisions"].append({"id": "W1-D8", "question": "Hold it?", "date": "2026-11-02", "source": "msg",
                                       "status": "open", "blocks": [{"id": "W1", "phase": "landing"}]})
        self.commit(merged_with_open_need)
        w1 = work(self.state, "W1")["layers"]
        self.serve(prs={layer["url"]: {"state": "MERGED", "headRefOid": layer["head"], "baseRefName": layer["base"]} for layer in w1})
        _, after, result = self.event("status")
        self.assertEqual(work(after, "W1")["state"], "ready")
        self.assertEqual({layer["status"] for layer in work(after, "W1")["layers"]}, {"merged"})
        self.assertIn("W1: recorded its forge facts from the forge; settle by hand", result.stdout)

    def test_a_failed_read_keeps_the_old_checked_time(self):
        changed, _, result = self.event("status")
        self.assertNotIn("work[W1].checkedAt", changed)
        self.assertIn("W1: could not read", result.stdout)

    def test_status_lists_what_to_do_now(self):
        def program(state):
            work(state, "W4")["required"] = True
            work(state, "W2")["owner"]["session"] = SESSION.format("w2")
            work(state, "W3")["owner"]["session"] = SESSION.format("w3")
        self.commit(program)
        self.serve(threads={"thread:w2": {"status": "idle", "updatedAt": "2026-11-02T15:00:00Z", "pendingRequestCount": 0},
                            "thread:w3": {"status": "running", "pendingRequestCount": 1}})
        result = self.run_record("status", "--stale-hours", "100000")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertIn("start: W4: Improve export progress estimates", lines)
        self.assertTrue(any(line.startswith("idle owner: W2: API owner is idle with no recorded wait (") for line in lines), lines)
        self.assertIn("approval: W3: Support worker waits on an approval in its thread", lines)
        self.assertFalse(any(line.startswith("idle owner: W3") for line in lines), "a running owner is not idle")
        self.assertTrue(any(line.startswith("need: W6-D1: Should expired export links remain visible? (") for line in lines))
        self.assertTrue(lines[[line.startswith("verdict:") for line in lines].index(True)].startswith("verdict: runnable"))
        self.assertFalse(any(line.startswith("stale:") for line in lines))
        self.assertTrue(any(line.startswith("stale:") for line in self.run_record("status").stdout.splitlines()))


def outcome(identity, state, finish="land", **fields):
    """A self-contained outcome with an owner session and the layer its state needs."""
    row = {"id": identity, "title": f"Work {identity}", "repo": "example/app", "kind": "outcome", "finishLine": finish,
           "state": state, "checkedAt": "2026-11-15T12:00:00Z"}
    if state != "planned":
        row["owner"] = {"name": f"Owner {identity}", "session": SESSION.format(identity), "start": "top-level", "route": "r"}
    if state in {"in-review", "ready", "landed"}:
        status = {"in-review": "open", "ready": "ready", "landed": "merged"}[state]
        row["layers"] = [{"id": f"{identity}-L1", "branch": f"b-{identity}", "status": status,
                          "url": f"https://example.com/app/pull/{identity}", "head": "aaaaaaa", "base": "main"}]
    if state == "shown":
        row["results"] = [{"label": "Preview", "url": "https://example.com/preview"}]
    return row | fields


def need(identity, blocks, phase, reversible=None, **fields):
    row = {"id": identity, "question": f"Question {identity}?", "date": "2026-11-15T10:00:00Z", "source": "msg",
           "status": "open", "blocks": [{"id": blocks, "phase": phase}]}
    if reversible is not None:
        row |= {"weight": "quick", "options": [{"label": "Yes", "effect": "Bounded", "recommended": True}
                                               | ({"reversible": True} if reversible else {}),
                                               {"label": "No", "effect": "Other"}]}
    return row | fields


def program(work_rows, decisions=(), waits=()):
    state = {"title": "Small", "goal": "Goal", "chief": "c", "next": "n", "request": {"text": "r"},
             "decisions": list(decisions), "work": list(work_rows)}
    if waits:
        state["waits"] = list(waits)
    return validate(state)


class VerdictTests(unittest.TestCase):
    AT = "2026-11-15T14:00:00Z"

    def verdict(self, state, threads=None):
        return assess(state, self.AT, threads or {}, 100000)

    def test_runnable_names_each_kind_of_work_the_coordinator_must_act_on(self):
        state = program([outcome("A", "planned"), outcome("B", "ready"), outcome("C", "building"),
                         outcome("D", "in-review")],
                        [need("D-D1", "D", "landing", status="answered", answer="Yes", answerSource="msg", applied=False)])
        result = self.verdict(state, {"C": {"status": "idle", "updatedAt": "2026-11-15T11:00:00Z"},
                                      "D": {"status": "running"}})
        self.assertEqual(result["verdict"], "runnable", "runnable wins over a running owner")
        self.assertEqual({(entry["kind"], entry["id"]) for entry in result["runnable"]},
                         {("start", "A"), ("release", "B"), ("idle owner", "C"), ("apply answer", "D-D1")})
        self.assertEqual(next(entry for entry in result["runnable"] if entry["id"] == "C")["age"], "3h00m")

    def test_working_when_an_owner_runs_and_nothing_is_runnable(self):
        state = program([outcome("A", "building"), outcome("B", "planned", blockedBy=["A"])])
        result = self.verdict(state, {"A": {"status": "running"}})
        self.assertEqual((result["verdict"], result["runnable"]), ("working", []))

    def test_waiting_lists_each_need_and_wait_with_its_age(self):
        state = program([outcome("A", "building"), outcome("B", "in-review")], [need("A-D1", "A", "proof")],
                        [{"date": "2026-11-15T13:30:00Z", "on": "PR B checks", "event": "CI finishes", "work": "B"}])
        result = self.verdict(state, {"A": {"status": "idle"}, "B": {"status": "completed"}})
        self.assertEqual(result["verdict"], "waiting", "working wins over waiting only while an owner runs")
        self.assertEqual([(entry["kind"], entry["id"], entry["age"]) for entry in result["waiting"]],
                         [("need", "A-D1", "4h00m"), ("wait", "B", "30m")])

    def test_done_when_every_outcome_is_terminal_or_at_its_stop(self):
        state = program([outcome("A", "landed"), outcome("B", "ready", finish="pr-review"), outcome("P", "planned", required=False)])
        self.assertEqual(self.verdict(state)["verdict"], "done")
        with_choice = program([outcome("A", "landed"), outcome("C", "shown", finish="try")], [need("C-T", "C", "landing")])
        self.assertEqual(self.verdict(with_choice)["verdict"], "waiting", "a shown Try's open choice wins over done")
        no_choice = self.verdict(program([outcome("A", "landed"), outcome("C", "shown", finish="try")]))
        self.assertEqual((no_choice["verdict"], [entry["kind"] for entry in no_choice["runnable"]]), ("runnable", ["orphan"]),
                         "a shown Try needs its choice recorded")
        program_wait = program([outcome("A", "landed")], waits=[{"date": "2026-11-15T12:00:00Z", "on": "Release CI", "event": "Green"}])
        self.assertEqual(self.verdict(program_wait)["verdict"], "waiting", "waiting wins over done")

    def test_a_reversible_halting_need_is_runnable_until_work_builds_on_it(self):
        state = program([outcome("A", "building")], [need("A-D1", "A", "proof", reversible=True)])
        result = self.verdict(state, {"A": {"status": "running"}})
        self.assertEqual(result["verdict"], "runnable")
        self.assertEqual([(entry["kind"], entry["id"]) for entry in result["runnable"]], [("provisional start", "A")])
        unmarked = program([outcome("A", "building")], [need("A-D1", "A", "proof", reversible=False)])
        self.assertEqual(self.verdict(unmarked, {"A": {"status": "running"}})["verdict"], "working",
                         "a quick pick is not reversible unless its recommended option says so")
        def built_on(basis):
            return program([outcome("A", "building", provisional={"basis": basis, "clears": "It is answered."})],
                           [need("A-D1", "A", "proof", reversible=True)])
        self.assertEqual(self.verdict(built_on("A-D1's recommended option."), {"A": {"status": "running"}})["runnable"], [])
        self.assertEqual([entry["id"] for entry in self.verdict(built_on("A-D10's recommended option."),
                                                                {"A": {"status": "running"}})["runnable"]], ["A"],
                         "A-D10 is not A-D1")
        login = program([outcome("A", "planned")], [need("A-D1", "A", "start", reversible=True), need("A-LOGIN", "A", "access")])
        self.assertEqual(self.verdict(login)["verdict"], "waiting", "a halting Need that is not reversible still holds it")
        for gate in ({"required": False}, {"blocked": "Needs a login"}):
            gated = program([outcome("A", "planned", **gate)], [need("A-D1", "A", "start", reversible=True)])
            with self.subTest(gate=gate):
                self.assertNotIn("provisional start", [entry["kind"] for entry in self.verdict(gated)["runnable"]])

    def now_line(self, state, identity, threads):
        """The page's now line for a row, after status records these thread facts."""
        for row in state["work"]:
            if row["id"] in threads:
                row["owner"]["seen"] = observation(threads[row["id"]], self.AT)
        return now_line(render(state), identity)

    def test_the_now_line_follows_what_status_finds_before_raw_holds(self):
        planned = program([outcome("A", "planned")], [need("A-D1", "A", "start", reversible=True)])
        self.assertEqual(self.now_line(planned, "A", {}), "Ready to start provisionally on A-D1's recommended option.")
        built_on = program([outcome("A", "building", provisional={"basis": "A-D1's recommended option.", "clears": "It is answered."})],
                           [need("A-D1", "A", "proof", reversible=True)])
        self.assertTrue(self.now_line(built_on, "A", {"A": {"status": "running"}}).startswith("Owner A is working."))
        idle = program([outcome("A", "building")], [need("A-D1", "A", "acceptance")])
        self.assertTrue(self.now_line(idle, "A", {"A": {"status": "idle"}}).startswith("Owner A is idle with no recorded wait."),
                        "an idle owner who owes work outranks a Need that lets work continue")
        held = program([outcome("A", "building")], [need("A-D1", "A", "proof")])
        self.assertTrue(self.now_line(held, "A", {"A": {"status": "idle"}}).startswith("Held until you answer A-D1."))

    def test_a_recorded_approval_shows_on_the_page_as_status_finds_it(self):
        state = program([outcome("A", "building")])
        thread = {"status": "running", "pendingRequestCount": 2}
        self.assertEqual(observation(thread, self.AT), {"state": "running", "at": self.AT, "approvals": 2})
        self.assertIn("approval", [entry["kind"] for entry in self.verdict(state, {"A": thread})["attention"]])
        self.assertTrue(self.now_line(state, "A", {"A": thread}).startswith("Owner A waits on an approval in its thread."))

    def test_a_blocked_idle_owner_waits_instead_of_running(self):
        state = program([outcome("A", "building", blocked="Needs the user's App Store login")])
        result = self.verdict(state, {"A": {"status": "idle"}})
        self.assertEqual((result["verdict"], [entry["kind"] for entry in result["waiting"]]), ("waiting", ["blocked"]))

    def test_the_digest_follows_facts_not_the_clock(self):
        state = program([outcome("A", "building")], [need("A-D1", "A", "proof")])
        first = self.verdict(state)
        later = assess(state, "2026-11-16T09:00:00Z", {}, 100000)
        self.assertEqual(first["digest"], later["digest"])
        self.assertNotEqual(first["waiting"][0]["age"], later["waiting"][0]["age"])
        state["decisions"].append(need("A-D2", "A", "access"))
        self.assertNotEqual(self.verdict(state)["digest"], first["digest"])
        review = program([outcome("B", "in-review")], waits=[{"date": "2026-11-15T13:00:00Z", "on": "CI", "event": "Green", "work": "B"}])
        before = self.verdict(review)["digest"]
        review["work"][0]["layers"][0]["status"] = "closed"
        self.assertNotEqual(self.verdict(review)["digest"], before, "a forge change under a wait changes the digest")
        for current in ("building", "unknown"):
            fields = {"unknownReason": "Owner went quiet"} if current == "unknown" else {}
            unread = program([outcome("C", current, **fields)])
            with self.subTest(state=current):
                self.assertEqual(self.verdict(unread, {"C": "could not read its thread: timeout"})["digest"],
                                 self.verdict(unread, {"C": "could not read its thread: refused"})["digest"])
                self.assertNotEqual(self.verdict(unread, {"C": "could not read its thread: timeout"})["digest"],
                                    self.verdict(unread, {"C": {"status": "running"}})["digest"])


class VerdictCommandTests(RecordCase):
    def test_exit_codes_and_json_carry_the_verdict(self):
        cases = {"done": program([outcome("A", "landed")]),
                 "waiting": program([outcome("A", "building")], [need("A-D1", "A", "proof")]),
                 "working": program([outcome("A", "building")]),
                 "runnable": program([outcome("A", "planned")])}
        for verdict, state in cases.items():
            self.program.write(state, "2026-11-15T13:00:00Z")
            self.serve(prs={"https://example.com/app/pull/A": {"state": "MERGED", "headRefOid": "aaaaaaa", "baseRefName": "main"}},
                       threads={"thread:A": {"status": "running" if verdict == "working" else "idle"}})
            result = self.run_record("status", "--json", "--exit-code")
            with self.subTest(verdict=verdict):
                self.assertEqual(json.loads(result.stdout)["verdict"], verdict, result.stderr)
                self.assertEqual(result.returncode, {"done": 0, "waiting": 3, "working": 4, "runnable": 5}[verdict])
                self.assertIn(f"verdict: {verdict}", result.stderr, "human output moves to stderr with --json")
                self.assertEqual(self.run_record("status").returncode, 0, "without --exit-code status exits 0")

    def test_a_waiting_status_says_what_it_waits_on_with_ages(self):
        state = program([outcome("A", "building", blocked="Needs the user's App Store login")],
                        [need("A-D1", "A", "proof")],
                        waits=[{"date": "2026-11-15T13:00:00Z", "on": "CI on #44", "event": "checks finish", "work": "A"}])
        self.program.write(state, "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "idle"}})
        line = next(text for text in self.run_record("status").stdout.splitlines() if text.startswith("say: "))
        self.assertRegex(line, r"^say: Waiting on A: Needs the user's App Store login; Inbox A-D1 \([0-9dhm]+\); "
                               r"A: CI on #44 until checks finish \([0-9dhm]+\)\. Nothing is runnable\.$")

    def heartbeat(self, *extra):
        before = self.commits()
        result = self.run_record("status", "--heartbeat", "--json", *extra)
        self.assertEqual((result.returncode, self.commits()), (0, before), "a heartbeat tick commits nothing")
        self.assertEqual(json.loads(self.program.source.read_text()), self.head(), "nor touches the record")
        return json.loads(result.stdout)["heartbeat"], result.stderr

    def test_a_heartbeat_stays_quiet_until_the_facts_change_and_wakes_on_runnable_work(self):
        self.program.write(program([outcome("A", "building")], [need("A-D1", "A", "acceptance")]), "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}})
        self.assertEqual(self.heartbeat()[0], "wake", "the first tick has no digest to compare")
        tick, output = self.heartbeat()
        self.assertEqual(tick, "quiet")
        self.assertIn("Skip SKILL.md and end the turn with a one-line acknowledgement (never empty text)", output)
        self.serve(threads={"thread:A": {"status": "idle"}})
        tick, output = self.heartbeat()
        self.assertEqual(tick, "wake", "an owner that went idle while owing work")
        self.assertIn("Check chief in HEAD:program.json", output)
        self.assertRegex(output, r"Re-read \S+/coordinator/SKILL\.md, run status")
        self.assertEqual(self.heartbeat()[0], "wake", "runnable work wakes every tick")

    def test_waiting_status_prints_cadence_hint_for_inbox_only_and_external_waits(self):
        # Single-row Inbox-only wait -> pause.
        self.program.write(program([outcome("A", "planned")], [need("A-D1", "A", "start")]), "2026-11-15T13:00:00Z")
        self.serve(threads={})
        inbox_only = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertIn("hint: 0 owners running (waiting purely on open Inbox); pause the heartbeat (enabled: false)", inbox_only)

        # Multi-outcome Inbox-only wait (B blockedBy A, A held by Inbox need) -> still pause.
        self.program.write(
            program([outcome("A", "planned"), outcome("B", "planned", blockedBy=["A"])], [need("A-D1", "A", "start")]),
            "2026-11-15T13:00:00Z",
        )
        chain_out = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertIn("hint: 0 owners running (waiting purely on open Inbox); pause the heartbeat (enabled: false)", chain_out)

        # Dependency on a stopped non-land PR (even alongside an Inbox need) -> adjust cadence, not Inbox-only pause.
        self.program.write(
            program([outcome("A", "ready", finish="pr-review"), outcome("B", "planned", blockedBy=["A"])],
                    [need("B-D1", "B", "start")]),
            "2026-11-15T13:00:00Z",
        )
        self.serve(prs={"https://example.com/app/pull/A": {"state": "OPEN", "headRefOid": "aaaaaaa", "baseRefName": "main"}},
                   threads={"thread:A": {"status": "idle"}})
        pr_dep_out = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertIn("hint: 0 owners running; adjust heartbeat cadence to the expected event", pr_dep_out)

        # External wait (including near-term CI) -> adjust cadence to expected event.
        self.program.write(
            program([outcome("A", "in-review")], waits=[{"date": "2026-11-15T13:00:00Z", "on": "CI checks (5m)", "event": "Green", "work": "A"}]),
            "2026-11-15T13:00:00Z",
        )
        external = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertIn("hint: 0 owners running; adjust heartbeat cadence to the expected event", external)

    def test_chief_thread_size_warning_in_status_and_once_per_heartbeat(self):
        self.assertEqual(chief_thread_id("[Prog](t3-thread://v2/env/chief-1)"), "chief-1")
        self.assertEqual(chief_thread_id("<t3-thread://v2/env/chief-2>"), "chief-2")
        self.assertEqual(chief_thread_id("https://app.t3.codes/threads/env/mcp%3Achief-3"), "mcp:chief-3")
        self.assertIsNone(chief_thread_id("Coordinator thread (example)"))

        state = program([outcome("A", "building")])
        state["chief"] = "[Prog](t3-thread://v2/env/chief-big)"
        self.program.write(state, "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}, "chief-big": {"status": "running", "runCount": 50, "itemCount": 900}})
        self.assertNotIn("coordinator thread is large", self.run_record("status", "--stale-hours", "1000000").stdout)
        self.heartbeat("--stale-hours", "1000000")
        self.assertEqual(self.heartbeat("--stale-hours", "1000000")[0], "quiet")

        # Stale non-chief heartbeat with mismatched --chief-id exits not-chief without mutating coordinator-seen.json.
        self.serve(threads={"thread:A": {"status": "running"}, "chief-big": {"status": "running", "runCount": 410, "itemCount": 2500}})
        tick_wrong, out_wrong = self.heartbeat("--stale-hours", "1000000", "--chief-id", "old-chief")
        self.assertEqual(tick_wrong, "not-chief")
        self.assertIn("Delete this stale heartbeat task and end the turn with a one-line note without acting on the record.", out_wrong)

        # Real chief still sees the one-time wake (not consumed by old-chief) and status shows exact counts.
        status_out = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertIn("note: chief: coordinator thread is large (410 runs, 2500 items; threshold 400 runs / 8000 items); keep this thread and read the committed record", status_out)
        tick, hb_out = self.heartbeat("--stale-hours", "1000000", "--chief-id", "chief-big")
        self.assertEqual(tick, "wake", "crossing the chief size threshold wakes once")
        self.assertIn("note: chief (chief-big): coordinator thread is large; keep this thread and read the committed record", hb_out)
        self.serve(threads={"thread:A": {"status": "running"}, "chief-big": {"status": "running", "runCount": 411, "itemCount": 2510}})
        self.assertEqual(self.heartbeat("--stale-hours", "1000000", "--chief-id", "chief-big")[0], "quiet",
                         "incrementing counts do not wake every tick")

        # Colon-prefixed MCP thread IDs (bare, Markdown link, or encoded URL) match without stripping the scheme prefix.
        mcp_id = "mcp:launch:717cda384adfa68b"
        mcp_state = program([outcome("A", "building")])
        mcp_state["chief"] = "[Prog](t3-thread://v2/env/mcp%3Alaunch%3A717cda384adfa68b)"
        self.program.write(mcp_state, "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}, mcp_id: {"status": "running", "runCount": 10, "itemCount": 100}})
        self.assertEqual(self.heartbeat("--stale-hours", "1000000", "--chief-id", mcp_id)[0], "quiet")
        self.assertEqual(self.heartbeat("--stale-hours", "1000000", "--chief-id", mcp_state["chief"])[0], "quiet")
        self.assertEqual(self.heartbeat("--stale-hours", "1000000", "--chief-id", "https://app.t3.codes/threads/env/mcp%3Alaunch%3A717cda384adfa68b")[0], "quiet")
        self.assertEqual(self.heartbeat("--stale-hours", "1000000", "--chief-id", "mcp:launch:other")[0], "not-chief")

        # Non-link prose chief warns with the repair command and proceeds normally (not refused).
        plain_state = program([outcome("A", "building")])
        plain_state["chief"] = "T3 thread 802fd57d (plain prose)"
        self.program.write(plain_state, "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}})
        tick_prose, out_prose = self.heartbeat("--stale-hours", "1000000", "--chief-id", "mcp:launch:717cda384adfa68b")
        self.assertEqual(tick_prose, "quiet")
        self.assertIn("warning: chief is not a thread link", out_prose)
        self.assertIn("record.py move --chief <this thread link> --takeover", out_prose)

        # itemCount >= 8000 triggers even with runCount < 400; OSError/ValueError return None; TimeoutExpired warns.
        self.assertIn("8500 items", check_chief_thread(state, lambda _id: {"runCount": 20, "itemCount": 8500}))
        self.assertIsNone(check_chief_thread(state, lambda _id: (_ for _ in ()).throw(OSError("no t3"))))
        self.assertIsNone(check_chief_thread(state, lambda _id: (_ for _ in ()).throw(ValueError("bad json"))))

        def timed_out(_identity):
            raise subprocess.TimeoutExpired(["t3"], 60)

        self.assertIn("timed out", check_chief_thread(state, timed_out))

        # Finished program with a large chief still emits heartbeat: done instead of a size warning;
        # and an uncommitted final merge (ready + merged PR) wakes without a spurious size warning.
        final_merge_state = program([outcome("A", "ready")])
        final_merge_state["chief"] = "[Prog](t3-thread://v2/env/chief-big)"
        self.program.write(final_merge_state, "2026-11-15T13:00:00Z")
        self.serve(prs={"https://example.com/app/pull/A": {"state": "MERGED", "headRefOid": "aaaaaaa", "baseRefName": "main"}},
                   threads={"thread:A": {"status": "idle"}, "chief-big": {"status": "running", "runCount": 500, "itemCount": 9000}})
        tick_final, final_out = self.heartbeat("--stale-hours", "1000000", "--chief-id", "chief-big")
        self.assertEqual(tick_final, "wake")
        self.assertNotIn("coordinator thread is large", final_out)

        done_state = program([outcome("A", "landed")])
        done_state["chief"] = "[Prog](t3-thread://v2/env/chief-big)"
        self.program.write(done_state, "2026-11-15T13:00:00Z")
        self.serve(prs={"https://example.com/app/pull/A": {"state": "MERGED", "headRefOid": "aaaaaaa", "baseRefName": "main"}},
                   threads={"chief-big": {"status": "running", "runCount": 500, "itemCount": 9000}})
        tick_done, done_out = self.heartbeat("--stale-hours", "1000000", "--chief-id", "chief-big")
        self.assertEqual(tick_done, "done")
        self.assertNotIn("coordinator thread is large", done_out)

    def test_unchanged_status_skips_commit_until_half_stale_window(self):
        state = program([outcome("A", "in-review")])
        self.program.write(state, "2026-11-15T13:00:00Z")
        pr = {"https://example.com/app/pull/A": {"state": "OPEN", "headRefOid": "aaaaaaa", "baseRefName": "main"}}
        self.serve(prs=pr, threads={"thread:A": {"status": "running"}})
        self.run_record("status")
        commits_after_first = self.commits()
        first_checked = work(self.head(), "A")["checkedAt"]
        first_seen_at = work(self.head(), "A")["owner"]["seen"]["at"]

        # Immediate second status with identical facts commits nothing and keeps timestamps.
        self.run_record("status")
        self.assertEqual(self.commits(), commits_after_first)
        self.assertEqual(work(self.head(), "A")["checkedAt"], first_checked)
        self.assertEqual(work(self.head(), "A")["owner"]["seen"]["at"], first_seen_at)

        # A real change inside the half-stale window updates checkedAt and commits immediately.
        self.serve(prs={"https://example.com/app/pull/A": {"state": "OPEN", "headRefOid": "bbbbbbb", "baseRefName": "main"}},
                   threads={"thread:A": {"status": "running"}})
        self.run_record("status")
        self.assertEqual(len(self.commits()), len(commits_after_first) + 1)
        self.assertIn("head moved to bbbbbbb", self.commits()[0])

        # Out-of-phase checkedAt (55m) and owner.seen.at (65m) refresh BOTH in one commit, so a follow-up commits nothing.
        now_ts = datetime.now(timezone.utc).timestamp()
        t55 = datetime.fromtimestamp(now_ts - 55 * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        t65 = datetime.fromtimestamp(now_ts - 65 * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        aged = self.head()
        work(aged, "A")["checkedAt"] = t55
        work(aged, "A")["owner"]["seen"]["at"] = t65
        self.program.write(aged, t55)
        commits_before_sync = self.commits()
        self.run_record("status")
        self.assertEqual(len(self.commits()), len(commits_before_sync) + 1)
        self.assertEqual(self.commits()[0], "status: checked")
        self.assertEqual(work(self.head(), "A")["checkedAt"], work(self.head(), "A")["owner"]["seen"]["at"])
        self.run_record("status")
        self.assertEqual(len(self.commits()), len(commits_before_sync) + 1, "synced timestamps skip follow-up commit")

        # Failed PR read past half-stale window leaves checkedAt untouched.
        t75 = datetime.fromtimestamp(now_ts - 75 * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        aged2 = self.head()
        work(aged2, "A")["checkedAt"] = t75
        work(aged2, "A")["owner"]["seen"]["at"] = t75
        self.program.write(aged2, t75)
        self.serve(prs={}, threads={"thread:A": {"status": "running"}})
        self.run_record("status")
        self.assertEqual(work(self.head(), "A")["checkedAt"], t75)

        # Rejected state transition (merged PR held by open landing decision) commits once for merged layer, not repeatedly.
        held_state = program([outcome("A", "ready")], [need("A-D1", "A", "landing")])
        self.program.write(held_state, "2026-11-15T13:00:00Z")
        self.serve(prs={"https://example.com/app/pull/A": {"state": "MERGED", "headRefOid": "aaaaaaa", "baseRefName": "main"}},
                   threads={"thread:A": {"status": "idle"}})
        first_held = self.run_record("status")
        self.assertIn("settle by hand", first_held.stdout)
        commits_after_held = self.commits()
        second_held = self.run_record("status")
        self.assertIn("settle by hand", second_held.stdout)
        self.assertEqual(self.commits(), commits_after_held, "repeated rejected transition must not commit inside half-stale window")

    def test_a_passing_turn_end_is_the_baseline_a_heartbeat_compares(self):
        self.program.write(program([outcome("A", "building")], [need("A-D1", "A", "proof")]), "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}})
        self.run_record("status")
        (self.program.folder / "command-center.next.html").replace(self.program.folder / "command-center.html")
        self.assertEqual(self.run_record("status", "--turn-end", "--stale-hours", "1000000").returncode, 0)
        self.assertEqual(self.heartbeat("--stale-hours", "1000000")[0], "quiet")

    def test_a_heartbeat_on_a_done_program_says_to_remove_itself(self):
        self.program.write(program([outcome("A", "landed")]), "2026-11-15T13:00:00Z")
        self.serve(prs={"https://example.com/app/pull/A": {"state": "MERGED", "headRefOid": "aaaaaaa", "baseRefName": "main"}})
        tick, output = self.heartbeat()
        self.assertEqual(tick, "done")
        self.assertIn("Delete the scheduled task in the record's grant.heartbeat", output)

    def test_a_live_owner_moving_between_running_and_waiting_keeps_the_heartbeat_quiet(self):
        self.program.write(program([outcome("A", "building")]), "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}})
        self.heartbeat()
        self.serve(threads={"thread:A": {"status": "waiting"}})
        self.assertEqual(self.heartbeat()[0], "quiet", "waiting on its own helpers is still working")

    def test_a_base_closing_under_provisional_work_wakes_the_coordinator_once(self):
        base = outcome("A", "in-review")
        built = outcome("B", "building", provisional={"basis": "A's layer A-L1", "clears": "A lands", "on": ["A"]},
                        layers=[{"id": "B-L1", "branch": "b-B", "status": "open", "url": "https://example.com/app/pull/B",
                                 "head": "bbbbbbb", "base": "b-A", "stackedOn": "A-L1"}])
        self.program.write(program([base, built], waits=[{"date": "2026-11-15T13:00:00Z", "on": "CI", "event": "Green",
                                                          "work": "A"}]), "2026-11-15T13:00:00Z")
        threads = {"thread:A": {"status": "running"}, "thread:B": {"status": "running"}}
        pr = {"state": "OPEN", "headRefOid": "aaaaaaa", "baseRefName": "main"}
        self.serve(prs={"https://example.com/app/pull/A": pr,
                        "https://example.com/app/pull/B": pr | {"headRefOid": "bbbbbbb", "baseRefName": "b-A"}},
                   threads=threads)
        self.heartbeat()
        self.assertEqual(self.heartbeat()[0], "quiet")
        self.serve(prs={"https://example.com/app/pull/A": pr | {"state": "CLOSED"},
                        "https://example.com/app/pull/B": pr | {"headRefOid": "bbbbbbb", "baseRefName": "b-A"}},
                   threads=threads)
        tick, output = self.heartbeat()
        self.assertEqual(tick, "wake", "the record rejects the closed base, so only the note shows it")
        self.assertIn("settle by hand", output)
        self.assertEqual(self.heartbeat()[0], "quiet", "a note already seen does not wake again")

    def test_a_last_merge_the_heartbeat_finds_wakes_the_coordinator_to_record_it(self):
        row = outcome("A", "ready")
        state = program([row])
        state["landings"] = [{"id": "L1", "date": "2026-11-15T13:00:00Z", "chief": "c", "lander": "Owner A", "target": "main",
                              "work": ["A"], "prs": [{"url": "https://example.com/app/pull/A", "head": "aaaaaaa", "base": "main"}],
                              "state": "submitted"}]
        self.program.write(state, "2026-11-15T13:00:00Z")
        self.serve(prs={"https://example.com/app/pull/A": {"state": "MERGED", "headRefOid": "aaaaaaa", "baseRefName": "main"}},
                   threads={"thread:A": {"status": "running"}})
        tick, output = self.heartbeat()
        self.assertEqual(tick, "wake", "done waits until the record shows it")
        self.assertIn("note: L1: landed", output)

    def test_a_failing_read_wakes_once_and_again_when_its_row_goes_stale(self):
        self.program.write(program([outcome("A", "in-review")], waits=[{"date": "2026-11-15T13:00:00Z", "on": "CI",
                                                                        "event": "Green", "work": "A"}]), "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}})
        fresh = ("--stale-hours", "1000000")
        tick, output = self.heartbeat(*fresh)
        self.assertEqual(tick, "wake")
        self.assertIn("note: A: could not read https://example.com/app/pull/A", output)
        self.assertEqual(self.heartbeat(*fresh)[0], "quiet", "the same failure does not wake every tick")
        tick, output = self.heartbeat()
        self.assertEqual(tick, "wake", "a row the heartbeat cannot see goes stale")
        self.assertIn("note: A: not observed since 2026-11-15T12:00:00Z", output)
        self.assertEqual(self.heartbeat()[0], "quiet")

    def test_proposed_work_waiting_on_a_stopped_outcome_lets_the_program_finish(self):
        state = program([outcome("A", "ready", finish="pr-review"),
                         outcome("B", "planned", required=False, blockedBy=["A"])])
        self.assertEqual(assess(state, VerdictTests.AT, {"A": {"status": "idle"}})["verdict"], "done")

    def test_a_dependency_alone_still_names_what_the_program_waits_on(self):
        self.program.write(program([outcome("A", "ready", finish="pr-review"), outcome("B", "planned", blockedBy=["A"])]),
                           "2026-11-15T13:00:00Z")
        self.serve(prs={"https://example.com/app/pull/A": {"state": "OPEN", "headRefOid": "aaaaaaa", "baseRefName": "main"}},
                   threads={"thread:A": {"status": "idle"}})
        self.assertIn("say: Waiting on B: needs A. Nothing is runnable.", self.run_record("status").stdout)

    def test_applied_clears_an_answer_once_its_owners_have_it(self):
        self.event("answer", "--decision", "W6-D1", "--option", "1", "--source", "msg")
        self.assertIn("apply answer: W6-D1", self.run_record("status").stdout)
        changed, after, _ = self.event("applied", "--decision", "W6-D1")
        self.assertEqual(changed, {"decisions[W6-D1].applied"})
        self.assertNotIn("apply answer", self.run_record("status").stdout)
        self.refused("applied", "--decision", "W6-D1", message="no answer waiting to be applied")


class PictureTests(RecordCase):
    def picture_file(self, name, content):
        path = self.program.folder.parent / name
        path.write_bytes(content)
        return path

    def committed_files(self):
        return sorted(at_head(self.program.folder, "show", "--name-only", "--format=", "HEAD").split())

    def test_an_owners_ask_carries_its_pictures_into_the_inbox(self):
        before, after, option = (self.picture_file(f"{label}.png", f"\x89PNG {label}".encode()) for label in ("before", "after", "option"))
        names = {path: content_name(path.read_bytes(), ".png") for path in (before, after, option)}
        ReportTests.write_report(self, {"outcome": "W1", "state": "building", "asks": [{
            "id": "W1-D9", "question": "Which empty state?", "meanwhile": "W1 pauses visual polish.",
            "recommendation": "Hint reduces empty-screen confusion.",
            "pictures": {"shape": "before-after", "images": [
                {"image": str(before)}, {"image": str(after), "caption": "With the hint"}]},
            "options": [{"label": "Hint", "effect": "Shows a hint.", "image": str(option), "recommended": True, "reversible": True},
                        {"label": "Blank", "effect": "Stays blank.", "reversible": True}]}]})
        _, record, result = self.event("report", "--work", "W1")
        need = decision(record, "W1-D9")
        self.assertEqual(need["status"], "untriaged")
        self.assertEqual(need["pictures"], {"shape": "before-after", "images": [
            {"image": names[before]}, {"image": names[after], "caption": "With the hint"}]})
        self.assertEqual(need["options"][0]["image"], names[option])
        self.assertEqual(self.committed_files(), sorted([*names.values(), "program.json"]))
        self.assertIn("page: blocked by untriaged ask(s) W1-D9", result.stdout)
        self.assertFalse((self.program.folder / "command-center.next.html").exists())
        self.event("escalate", "--decision", "W1-D9", "--class", "product", "--why", "User-visible empty-state UX")
        page = (self.program.folder / "command-center.next.html").read_text()
        self.assertIn('class="pictures before-after"', page)
        for name in names.values():
            self.assertEqual((self.program.folder / name).read_bytes(), next(path.read_bytes() for path in names if names[path] == name))

    def test_a_repeated_ask_needs_none_of_its_old_pictures(self):
        gone = self.program.folder.parent / "deleted-preview.png"
        ReportTests.write_report(self, {"outcome": "W1", "state": "building", "asks": [{
            "id": "W1-D2", "question": "Repeated", "pictures": {"images": [{"image": str(gone)}]},
            "options": [{"label": "A", "effect": "a", "image": str(gone)}, {"label": "B", "effect": "b"}]}]})
        _, record, result = self.event("report", "--work", "W1")
        self.assertIn("decision W1-D2 is already recorded", result.stdout)
        self.assertEqual(self.committed_files(), ["program.json"], "an ignored ask adds no picture")

    def test_picture_sets_an_open_decisions_pictures_or_one_options(self):
        first, second = self.picture_file("one.png", b"\x89PNG one"), self.picture_file("two.png", b"\x89PNG two")
        changed, record, result = self.event("picture", "--decision", "W5-T", "--shape", "before-after",
                                             "--image", str(first), "--image", str(second), "--caption", "After the fix")
        self.assertEqual(changed, {"decisions[W5-T].pictures"})
        self.assertEqual(decision(record, "W5-T")["pictures"], {"shape": "before-after", "images": [
            {"image": content_name(b"\x89PNG one", ".png")}, {"image": content_name(b"\x89PNG two", ".png"), "caption": "After the fix"}]})
        self.assertIn("page: behind record", result.stdout)
        changed, record, _ = self.event("picture", "--decision", "W5-T", "--option", "3", "--image", str(first))
        self.assertEqual(changed, {"decisions[W5-T].options"})
        self.assertEqual(decision(record, "W5-T")["options"][2]["image"], content_name(b"\x89PNG one", ".png"))
        _, record, _ = self.event("picture", "--decision", "W5-T", "--image", str(second))
        self.assertEqual(decision(record, "W5-T")["pictures"], {"images": [{"image": content_name(b"\x89PNG two", ".png")}]},
                         "a new set replaces the old one")
        self.refused("picture", "--decision", "W5-T", "--shape", "before-after", "--image", str(first), message="takes exactly 2 images")
        self.refused("picture", "--decision", "W0-D1", "--image", str(first), message="pictures go on untriaged or open decisions")
        self.refused("picture", "--decision", "W5-T", "--option", "1", "--image", str(first), "--image", str(second),
                     message="an option takes one picture")
        self.refused("picture", "--decision", "W5-T", "--image", str(self.program.folder.parent / "missing.png"), message="cannot read")

    def test_a_record_that_names_a_missing_picture_is_refused(self):
        self.event("picture", "--decision", "W5-T", "--image", str(self.picture_file("one.png", b"\x89PNG one")))
        (self.program.folder / content_name(b"\x89PNG one", ".png")).unlink()
        self.refused("wait", "--on", "PR 44 checks", "--event", "Checks finish", message="is missing from")


class TurnEndTests(RecordCase):
    def turn_end(self):
        before = self.commits()
        result = self.run_record("status", "--turn-end")
        self.assertEqual(self.commits(), before, "the turn-end check commits nothing")
        return result

    def publish(self):
        staged = self.program.folder / "command-center.next.html"
        if staged.exists():
            staged.replace(self.program.folder / "command-center.html")

    def covered(self, state):
        """Every open row has a live owner, a wait, an open decision, or a blocker."""
        for row in state["work"]:
            if row["state"] not in {"landed", "done", "scrapped", "planned"}:
                row["owner"]["session"] = SESSION.format(row["id"])
        work(state, "W4")["blockedBy"] = ["W1"]

    @unittest.skipUnless(shutil.which("blood"), "Blood compiler required")
    def test_heartbeat_and_briefs_preserve_passing_turn_baseline(self):
        self.commit(self.covered)
        live = {f"thread:{row['id']}": {"status": "running"} for row in self.state["work"]}
        self.serve(threads=live)
        self.run_record("status")
        self.publish()
        self.assertEqual(self.turn_end().returncode, 0)

        def changes():
            result = self.run_record("status", "--brief", "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)["changed"]

        self.assertEqual(changes(), [])
        self.serve(threads=live | {"thread:W3": {"status": "idle"}})
        self.run_record("status", "--heartbeat")
        self.assertIn("W3", changes())
        self.assertIn("W3", changes())

    def test_turn_end_fails_on_an_orphaned_item_and_passes_once_it_is_covered(self):
        self.commit(self.covered)
        live = {f"thread:{row['id']}": {"status": "running"} for row in self.state["work"]}
        self.serve(threads=live)
        self.run_record("status")
        self.publish()
        self.assertEqual(self.turn_end().returncode, 0)

        self.serve(threads=live | {"thread:W3": {"status": "idle", "updatedAt": "2026-11-02T16:00:00Z"}})
        result = self.turn_end()
        self.assertEqual(result.returncode, 1)
        self.assertIn("idle owner: W3: Support worker is idle with no recorded wait", result.stdout)
        self.assertIn("unrecorded: the owner state of W3 moved since status recorded it", result.stdout)

        self.event("wait", "--on", "Fixture repair", "--event", "Owner reports", "--work", "W3")
        self.publish()  # the page shows the wait
        result = self.turn_end()
        self.assertEqual(result.returncode, 1, "the page still shows W3 running")
        self.assertNotIn("idle owner", result.stdout)
        self.run_record("status")
        self.publish()
        self.assertEqual(self.turn_end().returncode, 0, "a recorded wait covers an idle owner")

        self.event("answer", "--decision", "W6-D1", "--option", "1", "--source", "msg")
        result = self.turn_end()
        self.assertEqual(result.returncode, 1)
        self.assertIn("apply answer: W6-D1", result.stdout)
        self.assertIn("page: behind record", result.stdout)
        self.event("applied", "--decision", "W6-D1")
        self.publish()
        self.assertEqual(self.turn_end().returncode, 0)

    def test_a_released_landing_with_an_idle_owner_is_orphaned(self):
        state = example()
        ready(state)
        state["waits"].append({"date": "2026-11-02", "on": "Fixture", "event": "Repaired", "work": "W3"})
        state["landings"].append({"id": "L2", "date": "2026-11-02", "chief": "c", "lander": "Retry owner", "target": "main",
                                  "work": ["W1"], "prs": [{"url": "https://example.com/exports/pull/42", "head": "4d1c9e2", "base": "main"}],
                                  "state": "released"})
        work(state, "W1")["owner"]["session"] = SESSION.format("w1")
        threads = {"W2": {"status": "running"}, "W6": {"status": "running"}, "W1": {"status": "idle"}}
        self.assertEqual(orphans(state, threads), ["W1 (ready): owner idle with landing L2 released"])
        self.assertEqual(orphans(state, threads | {"W1": {"status": "running"}}), [])

    def test_a_need_that_lets_work_continue_does_not_cover_an_idle_owner(self):
        state = example()
        work(state, "W6")["owner"]["session"] = SESSION.format("w6")
        threads = {"W6": {"status": "idle"}}
        self.assertIn("W6 (building): owner idle", orphans(state, threads))
        decision(state, "W6-D1")["blocks"] = [{"id": "W6", "phase": "proof"}]
        self.assertNotIn("W6 (building): owner idle", orphans(state, threads), "a halting Need covers it")

    def test_turn_end_fails_while_the_verdict_is_runnable(self):
        self.program.write(program([outcome("A", "building")], [need("A-D1", "A", "proof", reversible=True)]), "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}})
        self.turn_end()
        self.publish()
        result = self.turn_end()
        self.assertEqual(result.returncode, 1)
        self.assertIn("provisional start: A: build on A-D1's recommended option provisionally", result.stdout)
        self.assertNotIn("orphaned:", result.stdout)

    def test_turn_end_fails_while_the_record_has_an_uncommitted_change(self):
        self.state["next"] = "Hand edit in progress"
        self.program.write(self.state)
        self.assertIn("uncommitted: program.json has a change", self.turn_end().stdout)

    def test_orphans_name_each_uncovered_row(self):
        state = example()
        work(state, "W4")["required"] = True
        found = orphans(state, {})
        self.assertEqual(found, ["W2 (building): owner has no session to read", "W6 (building): owner has no session to read",
                                 "W3 (building): owner has no session to read", "W4 (planned): not started"],
                         "W6's open Need blocks only acceptance, so its owner should still be building")
        state["waits"].append({"date": "2026-11-02", "on": "Fixture", "event": "Repaired", "work": "W3"})
        work(state, "W4")["blocked"] = "Needs a design pass"
        self.assertEqual(orphans(state, {"W2": {"status": "running"}, "W6": {"status": "running"}}), [])
        landing = copy.deepcopy(state)
        ready(landing)
        self.assertEqual(orphans(landing, {"W2": {"status": "running"}, "W6": {"status": "running"}, "W1": {"status": "idle"}}),
                         ["W1 (ready): ready with no landing release"])
        work(landing, "W1")["finishLine"] = "pr-review"
        self.assertEqual(orphans(landing, {"W2": {"status": "running"}, "W6": {"status": "running"}}), [], "a requested PR state is a stop for the user")


class LifecycleMutationTests(RecordCase):
    def test_init_creates_git_repo_and_initial_commit(self):
        fresh = self.program.folder.parent / "fresh-program" / "program.json"
        env = {**GIT_ENV, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "T3CODE_CLI_PATH": str(self.bin / "t3"),
               "RECORD_FIXTURES": str(self.fixtures)}
        result = self.cli([
            "init", "--state", str(fresh),
            "--title", "Payments", "--goal", "Ship retries", "--chief", SESSION.format("chief"),
            "--request", "Ship retries cleanly", "--request-source", "User msg 1", "--next", "Add outcomes",
        ], env=env, process=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((fresh.parent / "reports").is_dir())
        state = json.loads(fresh.read_text())
        committed_state = json.loads(subprocess.run(
            ["git", "-C", str(fresh.parent), "show", "HEAD:program.json"],
            capture_output=True, text=True, check=True,
        ).stdout)
        self.assertEqual(state, committed_state)
        self.assertEqual((state["title"], state["next"], state["work"], state["decisions"]),
                         ("Payments", "Add outcomes", [], []))
        self.assertEqual(state["request"], {"text": "Ship retries cleanly", "sources": ["User msg 1"]})
        again = self.cli([
            "init", "--state", str(fresh),
            "--title", "Payments", "--goal", "Ship retries", "--chief", SESSION.format("chief"),
            "--request", "Ship retries cleanly",
        ], env=env, process=True)
        self.assertEqual(again.returncode, 1)
        self.assertIn("already exists", again.stderr)

        # Failed commit during init leaves neither file nor staged index entry.
        broken = self.program.folder.parent / "broken-init" / "program.json"
        broken.parent.mkdir()
        subprocess.run(["git", "-C", str(broken.parent), "init", "-q"], check=True, env=env)
        hook = broken.parent / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        failed = self.cli([
            "init", "--state", str(broken),
            "--title", "Broken", "--goal", "Fail commit", "--chief", SESSION.format("chief"),
            "--request", "Fail commit",
        ], env=env)
        self.assertEqual(failed.returncode, 1)
        self.assertFalse(broken.exists())
        staged = subprocess.run(["git", "-C", str(broken.parent), "ls-files"],
                                capture_output=True, text=True, check=True, env=env).stdout.strip()
        self.assertEqual(staged, "")

    def test_grant_updates_grant_landing_authority_and_hosting(self):
        _, after, _ = self.event(
            "grant", "--source", "User msg 2", "--start", "All program outcomes",
            "--resolve", "Settled reversible choices", "--user", "Merges and scope",
            "--heartbeat", "10m task T1",
            "--landing", "Scoped PRs once green", "--hosting", "https://claude.ai/artifacts/abc",
        )
        self.assertEqual(after["grant"]["start"], "All program outcomes")
        self.assertEqual(after["grant"]["heartbeat"], "10m task T1")
        self.assertEqual(after["landingAuthority"]["text"], "Scoped PRs once green")
        self.assertEqual(after["hosting"], "https://claude.ai/artifacts/abc")

        _, after, _ = self.event("grant", "--heartbeat", "20m task T1")
        self.assertEqual(after["grant"]["heartbeat"], "20m task T1")
        self.assertEqual(after["grant"]["start"], "All program outcomes")
        self.refused("grant", "--landing", "Need source", message="needs --source")
        self.refused("grant", "--start", "Widen without source", message="needs --source")
        self.refused("grant", "--resolve", "Widen without source", message="needs --source")
        self.refused("grant", "--next", "line1\u2028line2", "--heartbeat", "10m", message="one short line")
        self.refused("grant", message="at least one field")

    def test_work_add_and_update(self):
        _, after, _ = self.event(
            "work", "--id", "W9", "--add", "--title", "Add webhook", "--repo", "acme/app",
            "--finish-line", "land", "--finish-line-reason", "Settled and reversible",
            "--description", "Emit signed webhooks", "--scope", "src/webhooks/**",
            "--blocked-by", "W1", "--source", "Issue #9", "--optional",
        )
        row = work(after, "W9")
        self.assertEqual((row["state"], row["finishLine"], row["required"], row["blockedBy"]),
                         ("planned", "land", False, ["W1"]))
        self.refused("work", "--id", "W9", "--add", "--title", "Dup", "--repo", "acme/app", message="already exists")

        _, after, _ = self.event("work", "--id", "W9", "--required", "--clear-blocked-by",
                                 "--provisional-basis", "Waiting on W1", "--provisional-clears", "W1 lands",
                                 "--provisional-on", "W1")
        row = work(after, "W9")
        self.assertNotIn("required", row)
        self.assertNotIn("blockedBy", row)
        self.assertEqual(row["provisional"]["on"], ["W1"])
        self.refused("work", "--id", "W9", message="at least one field")

    def test_work_scrap_and_rebase_answer_decision_atomically(self):
        # W2 stacks on W1-L2 and is provisional on W1; scrap W1, then resolve W2's dead-base decision atomically.
        self.commit(lambda s: (
            work(s, "W1").update(state="scrapped"),
            work(s, "W1").pop("blocked", None),
            s["decisions"].append({
                "id": "W2-D9", "question": "W1 was scrapped. Scrap or rebase W2?",
                "date": "2026-11-02T17:10:00Z", "source": "Coordinator", "status": "open",
                "options": [
                    {"label": "Rebase onto main", "effect": "Drop W1 layer", "recommended": True, "reversible": True},
                    {"label": "Scrap W2", "effect": "Close W2", "reversible": False},
                ],
                "blocks": [{"id": "W2", "phase": "proof"}],
            }),
        ))
        _, after, _ = self.event(
            "work", "--id", "W2", "--rebase-onto", "main",
            "--decision", "W2-D9", "--option", "1", "--answer-source", "User msg 10",
        )
        w2 = work(after, "W2")
        self.assertEqual(w2["layers"][0]["base"], "main")
        self.assertNotIn("stackedOn", w2["layers"][0])
        self.assertNotIn("provisional", w2)
        self.assertEqual(decision(after, "W2-D9")["status"], "answered")

    def test_work_scrap_clears_blockers_and_answers_decision(self):
        self.commit(lambda s: decision(s, "W6-D1").update(
            question="Keep or scrap W6?",
            options=[
                {"label": "Rebase W6 onto main", "effect": "Keep W6", "recommended": True, "reversible": True},
                {"label": "Scrap W6", "effect": "Close W6", "reversible": False},
            ],
        ))
        self.refused(
            "work", "--id", "W1", "--scrap",
            "--decision", "W6-D1", "--option", "2", "--answer-source", "User msg 11",
            message="does not block W1",
        )
        _, after, _ = self.event(
            "work", "--id", "W6", "--scrap",
            "--decision", "W6-D1", "--option", "2", "--answer-source", "User msg 11",
        )
        self.assertEqual(work(after, "W6")["state"], "scrapped")
        self.assertNotIn("blocked", work(after, "W6"))
        self.assertEqual(decision(after, "W6-D1")["status"], "answered")

    def test_work_rebase_guards_next_limits_reopen_revision_and_provisional_draft(self):
        # 1. Rebasing ready work demotes readiness; --stack-on requires --rebase-onto and matching repo.
        self.commit(ready)
        self.refused("work", "--id", "W1", "--stack-on", "W2-L1", "--scope", "x", message="--stack-on requires --rebase-onto")
        self.refused("work", "--id", "W2", "--repo", "other/repo", "--rebase-onto", "feat/exports-schema",
                     "--stack-on", "W1-L1", message="cannot stack W2 (other/repo)")
        _, rebased, _ = self.event("work", "--id", "W1", "--rebase-onto", "release")
        self.assertEqual(work(rebased, "W1")["state"], "in-review")
        self.assertTrue(all(layer["status"] != "ready" for layer in work(rebased, "W1")["layers"]))

        # 2. Terminal --status guards and pending-landing fence on work.
        self.refused("work", "--id", "W4", "--status", "scrapped", message="use --scrap")
        self.refused("work", "--id", "W4", "--status", "landed", message="not --status landed")
        self.commit(ready)
        self.event("land", "--work", "W1")
        self.refused("work", "--id", "W1", "--scrap", message="pending landing")

        # 3. Rebasing off dead base onto an unmerged parent refreshes provisional; onto merged parent clears it.
        self.commit(lambda s: (
            work(s, "W1").update(state="scrapped"),
            work(s, "W1").pop("blocked", None),
            s["work"].append({
                "id": "W9", "title": "Alt parent", "repo": "example/exports", "kind": "outcome",
                "state": "in-review", "finishLine": "land", "checkedAt": "2026-11-02T17:00:00Z",
                "owner": {"name": "Alt owner", "start": "top-level", "route": "t3"},
                "layers": [{"id": "W9-L1", "branch": "feat/w9", "status": "open",
                            "url": "https://github.com/example/exports/pull/99", "base": "main"}],
            }),
            s["decisions"].append({
                "id": "W2-D8", "question": "W1 scrapped. Rebase or scrap W2?",
                "date": "2026-11-02T17:10:00Z", "source": "Coordinator", "status": "open",
                "options": [
                    {"label": "Rebase onto feat/w9", "effect": "Stack on W9", "recommended": True, "reversible": True},
                    {"label": "Scrap W2", "effect": "Close W2", "reversible": False},
                ],
                "blocks": [{"id": "W2", "phase": "proof"}],
            }),
        ))
        # Standalone answer fails validation while W2 still rests on dead W1; work --rebase-onto --decision succeeds.
        self.refused("answer", "--decision", "W2-D8", "--option", "1", "--source", "User chat", message="W2")
        _, after_rebase, _ = self.event(
            "work", "--id", "W2", "--rebase-onto", "feat/w9", "--stack-on", "W9-L1",
            "--provisional-clears", "W9 lands and canary passes",
            "--decision", "W2-D8", "--option", "1", "--answer-source", "User chat",
        )
        w2 = work(after_rebase, "W2")
        self.assertEqual(w2["provisional"]["on"], ["W9"])
        self.assertIn("W9", w2["provisional"]["basis"])
        self.assertEqual(w2["provisional"]["clears"], "W9 lands and canary passes")
        self.assertNotIn("W1", w2["provisional"]["clears"])
        self.assertEqual(decision(after_rebase, "W2-D8")["status"], "answered")

        # 4. Empty / multiline --next refused; init refuses staged deletion of program.json.
        self.refused("grant", "--heartbeat", "10m", "--next", "", message="one short line")
        self.refused("grant", "--heartbeat", "10m", "--next", "hello\n", message="one short line")
        deleted_repo = self.program.folder.parent / "staged-del" / "program.json"
        deleted_repo.parent.mkdir()
        env = {**GIT_ENV, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
               "T3CODE_CLI_PATH": str(self.bin / "t3"), "RECORD_FIXTURES": str(self.fixtures)}
        self.cli([
            "init", "--state", str(deleted_repo),
            "--title", "Keep", "--goal", "Keep", "--chief", SESSION.format("chief"), "--request", "Keep",
        ], check=True, env=env)
        subprocess.run(["git", "-C", str(deleted_repo.parent), "rm", "-q", "program.json"], check=True, env=env)
        reinit = self.cli([
            "init", "--state", str(deleted_repo),
            "--title", "Overwrite", "--goal", "No", "--chief", SESSION.format("chief"), "--request", "No",
        ], env=env)
        self.assertEqual(reinit.returncode, 1)
        self.assertIn("HEAD", reinit.stderr)

        # 5. Requested provisional pr-draft stops cleanly when ready; copied reopen prompt checks revision.
        self.commit(lambda s: work(s, "W2").update(
            finishLine="pr-draft", state="ready",
            provisional={"basis": "Waiting on W1", "clears": "W1 lands", "on": ["W1"]},
            layers=[dict(work(s, "W2")["layers"][0], status="draft", url="https://github.com/example/exports/pull/22")],
        ))
        found_draft = assess(self.head(), "2026-11-02T18:00:00Z", {})
        self.assertFalse(any(e["id"] == "W2" and e["kind"] in {"idle owner", "release"} for e in found_draft["runnable"]))
        resolved = next(r for r in self.head()["decisions"] if r["status"] == "resolved")
        good_reopen = decision_prompt(resolved, self.head(), "Reopen this decision.")
        self.refused("answer", "--pasted", "--source", "Copy",
                     stdin=good_reopen.replace(revision(resolved), "0000000000"), message="stale reopen prompt")
        self.refused("answer", "--pasted", "--source", "Copy", stdin=good_reopen, message="verified reopen request")

    def test_reopen_bumps_revision_rejecting_prior_opening_picks(self):
        d6 = decision(self.head(), "W6-D1")
        old_rev = revision(d6)
        _, _, _ = self.event("answer", "--decision", "W6-D1", "--option", "1", "--source", "User msg 1")
        _, reopened, _ = self.event("reopen", "--decision", "W6-D1", "--why", "Reconsider")
        new_d6 = decision(reopened, "W6-D1")
        self.assertEqual(new_d6["reopened"], 1)
        self.assertNotEqual(old_rev, revision(new_d6))
        stale_prompt = f'Decision "W6-D1" (revision {old_rev}): I choose option 1: {quoted(d6["options"][0]["label"])}\n'
        self.refused("answer", "--pasted", "--source", "Old copy", stdin=stale_prompt, message="ask again")

    def test_reopen_and_withdraw_preserve_history(self):
        resolved = next(row for row in self.state["decisions"] if row["status"] == "resolved")
        _, after, result = self.event("reopen", "--decision", resolved["id"], "--why", "User wants to revisit",
                                      "--block", "W1:landing")
        row = decision(after, resolved["id"])
        self.assertEqual(row["status"], "open")
        self.assertNotIn("basis", row)
        self.assertNotIn("answer", row)
        self.assertNotIn("applied", row)
        self.assertIn(resolved["answer"], row["rationale"])
        self.assertIn("reopened: User wants to revisit", row["rationale"])
        self.assertEqual(row["blocks"], [{"id": "W1", "phase": "landing"}])
        self.assertIn("move it to --to cancelling first", result.stdout)
        self.refused("reopen", "--decision", resolved["id"], "--why", "Again", message="only a resolved or answered decision")

        _, after, _ = self.event("withdraw", "--decision", resolved["id"], "--why", "Superseded by W9")
        row = decision(after, resolved["id"])
        self.assertEqual(row["status"], "withdrawn")
        self.assertIn("withdrawn: Superseded by W9", row["rationale"])
        self.refused("withdraw", "--decision", resolved["id"], "--why", "Again", message="already withdrawn")

    def test_bounce_preserves_coordinator_owned_gate_across_states_and_reasks(self):
        # 1) Bouncing a landing-phase gate on in-review work fails closed unless --hold or --unblock is explicit.
        def in_review_with_gate(state):
            state["decisions"].append({
                "id": "W1-GATE", "question": "Approve landing?", "date": "2026-11-02T17:00:00Z",
                "source": "reports/W1.md", "status": "open", "blocks": [{"id": "W1", "phase": "landing"}],
            })
            state["decisions"].append({
                "id": "W1-NOTE", "question": "Optional polish?", "date": "2026-11-02T17:00:00Z",
                "source": "reports/W1.md", "status": "open", "blocks": [{"id": "W1", "phase": "acceptance"}],
            })

        self.commit(in_review_with_gate)
        self.refused("bounce", "--decision", "W1-GATE", "--missing", "Attach before/after renders",
                     message="gates landing or ready/shown work (W1)")
        _, held_after, _ = self.event("bounce", "--decision", "W1-GATE", "--missing", "Attach before/after renders", "--hold")
        self.assertIs(decision(held_after, "W1-GATE")["hold"], True)
        self.assertNotIn("blocked", work(held_after, "W1"))
        self.event("applied", "--decision", "W1-GATE")

        # 2) Owner reports ready with blocked:null (and ready layers) — bounce --hold stays in effect and blocks land.
        report_path = self.program.folder / "reports" / "W1.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        w1_layers = [dict(layer, status="ready") for layer in work(self.head(), "W1")["layers"]]
        report_path.write_text("```json\n" + json.dumps({
            "outcome": "W1", "state": "ready", "layers": w1_layers, "blocked": None,
        }) + "\n```\n")
        self.event("report", "--work", "W1")
        # Now W1 is ready, so bouncing W1-NOTE (acceptance phase) also fails closed without --hold/--unblock.
        self.refused("bounce", "--decision", "W1-NOTE", "--missing", "Non-blocking polish",
                     message="gates landing or ready/shown work (W1)")
        self.event("bounce", "--decision", "W1-NOTE", "--missing", "Non-blocking polish", "--unblock")
        self.event("applied", "--decision", "W1-NOTE")
        self.refused("land", "--work", "W1", message="W1 is held by W1-GATE")

        # 3) Re-submitting the bounced ID directly is refused; re-submitting a new ID with supersedes links and replaces it.
        report_path.write_text("```json\n" + json.dumps({
            "outcome": "W1", "state": "ready", "layers": w1_layers,
            "asks": [{"id": "W1-GATE", "question": "Retry same ID?", "phase": "landing"}],
        }) + "\n```\n")
        self.refused("report", "--work", "W1", message="was bounced; submit a new id with supersedes: 'W1-GATE'")

        report_path.write_text("```json\n" + json.dumps({
            "outcome": "W1", "state": "ready", "layers": w1_layers,
            "asks": [{
                "id": "W1-GATE2", "supersedes": "W1-GATE", "question": "Approve landing with renders?",
                "options": [
                    {"label": "Land W1", "effect": "Merges W1.", "recommended": True},
                    {"label": "Hold", "effect": "Keeps PR open."},
                ],
            }],
        }) + "\n```\n")
        _, sup_after, _ = self.event("report", "--work", "W1")
        old_gate = decision(sup_after, "W1-GATE")
        new_gate = decision(sup_after, "W1-GATE2")
        self.assertEqual(old_gate["status"], "withdrawn")
        self.assertNotIn("hold", old_gate)
        self.assertIn("superseded by W1-GATE2", old_gate["rationale"])
        self.assertEqual(new_gate["status"], "untriaged")
        self.assertEqual(new_gate["supersedes"], "W1-GATE")
        self.assertEqual(new_gate["blocks"], [{"id": "W1", "phase": "landing"}])
        self.refused("land", "--work", "W1", message="W1 is held by W1-GATE2")

        # 4) Coordinator can also bounce with --hold and explicitly withdraw the held bounce to release the gate.
        self.event("bounce", "--decision", "W1-GATE2", "--missing", "No longer needed", "--hold")
        _, withdrawn_after, _ = self.event("withdraw", "--decision", "W1-GATE2", "--why", "Gate cleared by user")
        self.assertEqual(decision(withdrawn_after, "W1-GATE2")["status"], "withdrawn")
        self.assertNotIn("hold", decision(withdrawn_after, "W1-GATE2"))
        _, _, _ = self.event("land", "--work", "W1")

    def test_bounce_and_supersedes_keep_inbox_clean(self):
        # Add coordinator-authored and multi-work asks up front before recording event commits.
        def add_guarded_decisions(state):
            state["decisions"].append({
                "id": "W6-COORD", "question": "Coordinator gate?", "date": "2026-11-02T17:00:00Z",
                "source": "Coordinator note", "status": "open", "blocks": [{"id": "W6", "phase": "landing"}],
            })
            state["decisions"].append({
                "id": "W6-SHARED", "question": "Shared gate?", "date": "2026-11-02T17:00:00Z",
                "source": "reports/W6.md", "status": "open",
                "blocks": [{"id": "W6", "phase": "landing"}, {"id": "W2", "phase": "landing"}],
            })

        self.commit(add_guarded_decisions)

        # Bounce an open ask back to its owner; applied=False keeps it runnable and fails turn-end until applied.
        _, after, result = self.event("bounce", "--decision", "W6-D1", "--missing", "Check OpenAPI spec and use browse first")
        bounced = decision(after, "W6-D1")
        self.assertEqual(bounced["status"], "bounced")
        self.assertIs(bounced["applied"], False)
        self.assertIn("bounced: Check OpenAPI spec and use browse first", bounced["rationale"])
        self.assertIn("return W6-D1 to W6", result.stdout)
        self.assertIn("pass your bounce to W6", " ".join(entry["text"] for entry in assess(after, "2026-11-02T17:30:00Z", {})["runnable"]))
        (self.program.folder / "command-center.next.html").replace(self.program.folder / "command-center.html")
        turn_end_pending = self.run_record("status", "--turn-end", "--stale-hours", "1000000")
        self.assertNotEqual(turn_end_pending.returncode, 0)
        self.assertIn("W6-D1", turn_end_pending.stdout + turn_end_pending.stderr)

        _, applied_after, _ = self.event("applied", "--decision", "W6-D1")
        self.assertNotIn("applied", decision(applied_after, "W6-D1"))
        self.assertNotIn("W6-D1", [entry["id"] for entry in assess(applied_after, "2026-11-02T17:35:00Z", {})["runnable"]])

        self.refused("bounce", "--decision", "W6-D1", "--missing", "Again", message="only an untriaged or open decision can be bounced")
        self.refused("answer", "--decision", "W6-D1", "--option", "1", "--source", "User", message="was bounced")
        self.refused("resolve", "--decision", "W6-D1", "--option", "1", "--basis", "Rule", message="was bounced")
        self.refused("reopen", "--decision", "W6-D1", "--why", "Reopen bounced", message="only a resolved or answered decision")
        self.refused("withdraw", "--decision", "W6-D1", "--why", "Already closed", message="already bounced")

        # Owner submits a new ask, then supersedes it atomically in a follow-up report.
        def put_report(work_id, block):
            report_path = self.program.folder / "reports" / f"{work_id}.md"
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text("```json\n" + json.dumps(block) + "\n```\n")

        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{
                "id": "W6-D2", "question": "First draft question?", "phase": "landing",
                "options": [
                    {"label": "Do A", "effect": "Does A.", "recommended": True, "reversible": True},
                    {"label": "Do B", "effect": "Does B.", "reversible": True},
                ],
            }],
        })
        _, after_first, res_first = self.event("report", "--work", "W6")
        self.assertEqual(decision(after_first, "W6-D2")["status"], "untriaged")
        self.assertIn("bounce", res_first.stdout)

        # Invalid supersedes (missing/withdrawn, cross-work, coordinator-authored, multi-work, or user-reopened) are refused.
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{
                "id": "W6-D3", "supersedes": "W6-NOPE", "question": "Bad supersede?", "phase": "proof",
                "options": [
                    {"label": "Do A", "effect": "Does A.", "recommended": True, "reversible": True},
                    {"label": "Do B", "effect": "Does B.", "reversible": True},
                ],
            }],
        })
        self.refused("report", "--work", "W6", message="must name an untriaged, open, or bounced decision")

        # Sibling owner W2 cannot supersede W6's untriaged ask W6-D2.
        put_report("W2", {
            "outcome": "W2", "state": "building",
            "asks": [{
                "id": "W2-D9", "supersedes": "W6-D2", "question": "Cross-work hijack?", "phase": "proof",
                "options": [
                    {"label": "Do A", "effect": "Does A.", "recommended": True},
                    {"label": "Do B", "effect": "Does B."},
                ],
            }],
        })
        self.refused("report", "--work", "W2", message="can only revise an untriaged, open, or bounced ask from reports/W2.md")
        self.assertEqual(decision(self.head(), "W6-D2")["status"], "untriaged")

        # Coordinator-authored or multi-work asks cannot be superseded by a single owner report.
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-HIJACK1", "supersedes": "W6-COORD", "question": "Try?", "phase": "proof"}],
        })
        self.refused("report", "--work", "W6", message="can only revise an untriaged, open, or bounced ask from reports/W6.md")

        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-HIJACK2", "supersedes": "W6-SHARED", "question": "Try shared?", "phase": "proof"}],
        })
        self.refused("report", "--work", "W6", message="also blocks W2")

        # Valid supersedes withdraws W6-D2 and records W6-D3 atomically, preserving W6-D2's landing phase when omitted.
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{
                "id": "W6-D3", "supersedes": "W6-D2", "question": "Refined question with evidence?",
                "meanwhile": "W6 continues local tests.",
                "recommendation": "Do A is reversible and matches convention.",
                "options": [
                    {"label": "Do A", "effect": "Does A.", "recommended": True, "reversible": True},
                    {"label": "Do B", "effect": "Does B.", "reversible": True},
                ],
            }],
        })
        _, after_sup, res_sup = self.event("report", "--work", "W6")
        self.assertEqual(decision(after_sup, "W6-D2")["status"], "withdrawn")
        self.assertIn("superseded by W6-D3", decision(after_sup, "W6-D2")["rationale"])
        self.assertEqual(decision(after_sup, "W6-D3")["status"], "untriaged")
        self.assertEqual(decision(after_sup, "W6-D3")["supersedes"], "W6-D2")
        self.assertEqual(decision(after_sup, "W6-D3")["blocks"], [{"id": "W6", "phase": "landing"}])
        self.assertIn("withdrew W6-D2", res_sup.stdout)

        # Escalate W6-D3 before user answers it, then verify a reopened decision cannot be superseded or bounced.
        self.event("escalate", "--decision", "W6-D3", "--class", "product", "--why", "User-visible choice")
        self.event("answer", "--decision", "W6-D3", "--option", "1", "--source", "User msg")
        self.event("applied", "--decision", "W6-D3")
        self.event("reopen", "--decision", "W6-D3", "--why", "User changed mind")
        self.refused("bounce", "--decision", "W6-D3", "--missing", "Try bounce", message="was reopened by the user")
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-D4", "supersedes": "W6-D3", "question": "Overwrite reopen?", "phase": "proof"}],
        })
        self.refused("report", "--work", "W6", message="was reopened by the user")

    def test_untriaged_ask_enforces_triage_escalation_completeness_and_bounce_cap(self):
        def put_report(work_id, block):
            report_path = self.program.folder / "reports" / f"{work_id}.md"
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text("```json\n" + json.dumps(block) + "\n```\n")

        # 1) Owner ask is ingested as untriaged, blocks staging/turn-end, refuses user answer, and surfaces as runnable.
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{
                "id": "W6-A1", "question": "Spend $25/mo on external queue?", "phase": "proof",
                "options": [
                    {"label": "Use managed queue", "effect": "Costs $25/mo."},
                    {"label": "Use local queue", "effect": "Free; local only."},
                ],
            }],
        })
        _, after_rep, res_rep = self.event("report", "--work", "W6")
        self.assertEqual(decision(after_rep, "W6-A1")["status"], "untriaged")
        self.assertIn("page: blocked by untriaged ask(s) W6-A1", res_rep.stdout)
        self.assertFalse((self.program.folder / "command-center.next.html").exists())
        self.refused("answer", "--decision", "W6-A1", "--option", "1", "--source", "User", message="is untriaged")

        te = self.run_record("status", "--turn-end", "--stale-hours", "1000000", "--json")
        self.assertEqual(te.returncode, 1)
        payload = json.loads(te.stdout)
        self.assertEqual(payload["verdict"], "runnable")
        self.assertEqual(payload["page"], "blocked")
        self.assertIn(("triage ask", "W6-A1"), [(e["kind"], e["id"]) for e in payload["runnable"]])

        # 2) Escalating an incomplete ask fails closed; conflicting --reversible/--irreversible is refused;
        # filling missing fields via escalate flags succeeds.
        self.refused("escalate", "--decision", "W6-A1", "--class", "spend", "--why", "$25/mo vendor cost",
                     message="exactly one recommended option")
        self.refused("escalate", "--decision", "W6-A1", "--class", "spend", "--why", "$25/mo vendor cost",
                     "--reversible", "1", "--irreversible", "1",
                     message="cannot be both --reversible and --irreversible")
        _, esc_after, esc_res = self.event(
            "escalate", "--decision", "W6-A1", "--class", "spend", "--why", "$25/mo vendor cost",
            "--recommended", "2", "--irreversible", "1", "--reversible", "2",
            "--recommendation", "Local queue is free and sufficient for v1.",
            "--meanwhile", "W6 continues unit tests.",
        )
        esc_row = decision(esc_after, "W6-A1")
        self.assertEqual(esc_row["status"], "open")
        self.assertEqual(esc_row["escalation"], {"class": "spend", "reason": "$25/mo vendor cost"})
        self.assertIn("page: behind record", esc_res.stdout)
        self.assertTrue((self.program.folder / "command-center.next.html").exists())
        self.refused("escalate", "--decision", "W6-A1", "--class", "spend", "--why", "again",
                     message="only an untriaged ask can be escalated")

        # 3) --class grant-user requires grant.user in program record, and succeeds once grant.user is present.
        self.commit(lambda s: s.pop("grant", None))
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{
                "id": "W6-GU1", "question": "Hold release?", "phase": "acceptance",
                "meanwhile": "W6 waits.", "recommendation": "Hold until sign-off.",
                "options": [
                    {"label": "Hold", "effect": "Waits.", "recommended": True, "reversible": True},
                    {"label": "Ship", "effect": "Ships.", "reversible": False},
                ],
            }],
        })
        self.event("report", "--work", "W6")
        self.refused("escalate", "--decision", "W6-GU1", "--class", "grant-user", "--why", "Custom hold",
                     message="requires grant.user")
        self.event("grant", "--source", "User msg", "--start", "All", "--resolve", "Reversible",
                   "--user", "Release sign-off hold")
        _, gu_after, _ = self.event("escalate", "--decision", "W6-GU1", "--class", "grant-user",
                                    "--why", "Release sign-off hold")
        self.assertEqual(decision(gu_after, "W6-GU1")["status"], "open")
        self.assertEqual(decision(gu_after, "W6-GU1")["escalation"]["class"], "grant-user")

        # picture and withdraw work on untriaged asks.
        img_file = self.program.folder / "raw-shot.png"
        img_file.write_bytes(b"\x89PNG\r\n\x1a\nfake-png-bytes")
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-PW1", "question": "Visual pick?", "phase": "acceptance"}],
        })
        self.event("report", "--work", "W6")
        _, pic_after, _ = self.event("picture", "--decision", "W6-PW1", "--image", str(img_file))
        self.assertEqual(len(decision(pic_after, "W6-PW1")["pictures"]["images"]), 1)
        _, wd_after, _ = self.event("withdraw", "--decision", "W6-PW1", "--why", "No longer needed")
        self.assertEqual(decision(wd_after, "W6-PW1")["status"], "withdrawn")

        # 4) 3rd-bounce cap along structured supersedes chain (ignoring unrelated rationale text),
        # and F3: escalate --option/--effect resolves an optionless 3rd-attempt reserved ask without deadlock.
        self.commit(lambda s: s["decisions"].append({
            "id": "W6-NOISE", "question": "Unrelated?", "date": "2026-11-02T17:00:00Z",
            "source": "reports/W6.md", "status": "withdrawn",
            "rationale": "2026-11-02T17:01:00Z: bounced: old 2026-11-02T17:02:00Z: withdrawn: superseded by W6-B1",
        }))
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-B1", "question": "Attempt 1?", "phase": "proof"}],
        })
        self.event("report", "--work", "W6")
        self.event("bounce", "--decision", "W6-B1", "--missing", "Missing evidence 1")
        self.event("applied", "--decision", "W6-B1")

        # Non-bounced intermediate revision (W6-B2 -> superseded directly by W6-B2R) does not count as a bounce.
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-B2", "supersedes": "W6-B1", "question": "Attempt 2?", "phase": "proof"}],
        })
        self.event("report", "--work", "W6")
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-B2R", "supersedes": "W6-B2", "question": "Attempt 2 revised?", "phase": "proof"}],
        })
        self.event("report", "--work", "W6")
        self.event("bounce", "--decision", "W6-B2R", "--missing", "Missing evidence 2")
        self.event("applied", "--decision", "W6-B2R")

        # Attempt 3 still has 0 options: 3rd bounce refused; escalate without options fails;
        # escalate with --option/--effect pairs supplies complete options and unblocks staging.
        put_report("W6", {
            "outcome": "W6", "state": "building",
            "asks": [{"id": "W6-B3", "supersedes": "W6-B2R", "question": "Sign into staging?", "phase": "access"}],
        })
        self.event("report", "--work", "W6")
        self.refused("bounce", "--decision", "W6-B3", "--missing", "Missing evidence 3",
                     message="already has 2 prior bounces in its supersedes chain (W6-B3 -> W6-B2R -> W6-B2 -> W6-B1)")
        self.refused("escalate", "--decision", "W6-B3", "--class", "access", "--why", "Needs user sign-in",
                     "--option", "Done — access is ready",
                     message="each --option needs a following --effect")
        _, b3_after, b3_res = self.event(
            "escalate", "--decision", "W6-B3", "--class", "access", "--why", "Needs user sign-in",
            "--option", "Done — access is ready", "--effect", "Unblocks W6 staging proof.",
            "--option", "Defer W6", "--effect", "Pauses W6 until staging access is ready.",
            "--recommended", "1", "--reversible", "1", "--reversible", "2",
            "--recommendation", "Sign in now so W6 can finish proof.",
            "--meanwhile", "Other outcomes continue.",
        )
        b3_row = decision(b3_after, "W6-B3")
        self.assertEqual(b3_row["status"], "open")
        self.assertEqual([o["label"] for o in b3_row["options"]], ["Done — access is ready", "Defer W6"])
        self.assertIn("page: behind record", b3_res.stdout)

    def test_write_ownership_enforcement_and_takeover(self):
        chief_link = "[Prog](https://app.t3.codes/threads/env/thread%3Achief-1)"
        self.commit(lambda s: s.update(chief=chief_link))

        # Matching T3CODE_THREAD_ID allows writes; mismatched T3CODE_THREAD_ID refuses writes without modifying state.
        ok_env = {**GIT_ENV, "T3CODE_THREAD_ID": "thread:chief-1"}
        bad_env = {**GIT_ENV, "T3CODE_THREAD_ID": "thread:other-worker"}

        ok_res = self.cli(
            ["wait", "--state", str(self.program.source),
             "--on", "Owner", "--event", "Report", "--work", "W1"],
            env=ok_env,
        )
        self.assertEqual(ok_res.returncode, 0, ok_res.stderr)

        before_commits = self.commits()
        refused_res = self.cli(
            ["wait", "--state", str(self.program.source),
             "--on", "Hijack", "--event", "Never", "--work", "W1"],
            env=bad_env,
        )
        self.assertEqual(refused_res.returncode, 1)
        self.assertIn("not the program's coordinator (chief is thread:chief-1)", refused_res.stderr)
        self.assertIn("references/coordinator-move.md#check-the-coordinator", refused_res.stderr)
        self.assertEqual(self.commits(), before_commits)

        # Explicit --chief-id also fences writes even without T3CODE_THREAD_ID.
        self.refused("wait", "--chief-id", "thread:wrong", "--on", "Hijack", "--event", "Never", "--work", "W1",
                     message="not the program's coordinator (chief is thread:chief-1)")

        # F2: Spoofed --chief-id cannot override ambient T3CODE_THREAD_ID on writes, status, turn-end, or heartbeat.
        for cmd in (
            ["wait", "--state", str(self.program.source), "--chief-id", "thread:chief-1",
             "--on", "Spoof", "--event", "Never", "--work", "W1"],
            ["status", "--state", str(self.program.source), "--chief-id", "thread:chief-1"],
            ["status", "--state", str(self.program.source), "--turn-end", "--chief-id", "thread:chief-1"],
            ["status", "--state", str(self.program.source), "--heartbeat", "--chief-id", "thread:chief-1"],
        ):
            spoof = self.cli(cmd, env=bad_env)
            self.assertEqual(spoof.returncode, 1, cmd)
            self.assertIn("does not match this thread's T3CODE_THREAD_ID", spoof.stderr)

        # status and status --turn-end refuse mismatched T3CODE_THREAD_ID without --chief-id.
        for flag in ([], ["--turn-end"]):
            st_refused = self.cli(
                ["status", "--state", str(self.program.source), *flag],
                env=bad_env,
            )
            self.assertEqual(st_refused.returncode, 1)
            self.assertIn("not the program's coordinator (chief is thread:chief-1)", st_refused.stderr)

        # Non-link prose chief warns with the repair command and proceeds on writes and status; real move --takeover repairs it.
        self.commit(lambda s: s.update(chief="Legacy coordinator prose"))
        prose_write = self.run_record("wait", "--on", "Owner", "--event", "Report", "--work", "W1",
                                      env={"T3CODE_THREAD_ID": "thread:chief-1"})
        self.assertEqual(prose_write.returncode, 0, prose_write.stderr)
        self.assertIn("warning: chief is not a thread link", prose_write.stderr)
        self.assertIn("record.py move --chief <this thread link> --takeover", prose_write.stderr)
        prose_status = self.run_record("status", "--stale-hours", "1000000",
                                       env={"T3CODE_THREAD_ID": "thread:chief-1"})
        self.assertEqual(prose_status.returncode, 0, prose_status.stderr)
        self.assertIn("warning: chief is not a thread link", prose_status.stderr)
        repair_move = self.run_record("move", "--chief", chief_link, "--takeover",
                                      env={"T3CODE_THREAD_ID": "thread:chief-1"})
        self.assertEqual(repair_move.returncode, 0, repair_move.stderr)
        self.assertEqual(self.head()["chief"], chief_link)

        # init with T3CODE_THREAD_ID refuses a mismatched --chief link, accepts matching link, and warns+proceeds on prose.
        with tempfile.TemporaryDirectory() as tmp:
            wrong_init_path = Path(tmp) / "wrong" / "program.json"
            wrong_init = self.cli(
                ["init", "--state", str(wrong_init_path),
                 "--title", "T", "--goal", "G", "--chief", "https://app.t3.codes/threads/env/thread%3Aother-worker",
                 "--request", "R"],
                env=ok_env,
            )
            self.assertEqual(wrong_init.returncode, 1)
            self.assertIn("not the program's coordinator (chief is thread:other-worker)", wrong_init.stderr)
            self.assertFalse(wrong_init_path.exists())

            ok_init_path = Path(tmp) / "ok" / "program.json"
            ok_init = self.cli(
                ["init", "--state", str(ok_init_path),
                 "--title", "T", "--goal", "G", "--chief", chief_link, "--request", "R"],
                env=ok_env,
            )
            self.assertEqual(ok_init.returncode, 0, ok_init.stderr)
            self.assertEqual(ok_init.stderr, "")

            prose_init_path = Path(tmp) / "prose" / "program.json"
            prose_init = self.cli(
                ["init", "--state", str(prose_init_path),
                 "--title", "T", "--goal", "G", "--chief", "Coordinator (this thread)", "--request", "R"],
                env=ok_env,
            )
            self.assertEqual(prose_init.returncode, 0, prose_init.stderr)
            self.assertIn("warning: chief is not a thread link", prose_init.stderr)

        # Raw T3CODE_THREAD_ID with literal %3A matches double-encoded T3 URLs (like delegated task links).
        raw_id = "thread:delegated-task:command%3Amcp%3Aabc"
        encoded_link = "https://app.t3.codes/threads/env/thread%3Adelegated-task%3Acommand%253Amcp%253Aabc"
        self.commit(lambda s: s.update(chief=encoded_link))
        deleg_ok = self.cli(
            ["wait", "--state", str(self.program.source),
             "--on", "Deleg", "--event", "Done", "--work", "W1"],
            env={**GIT_ENV, "T3CODE_THREAD_ID": raw_id},
        )
        self.assertEqual(deleg_ok.returncode, 0, deleg_ok.stderr)

        # Resume-from-new-thread takeover with a pending landing: status and move refuse until landing is fenced and withdrawn.
        new_chief_env = {"T3CODE_THREAD_ID": "thread:other-worker"}
        new_chief_link = "https://app.t3.codes/threads/env/thread%3Aother-worker"
        self.commit(lambda s: (
            s.update(chief=chief_link),
            s.setdefault("landings", []).append({
                "id": "L2", "date": "2026-11-02T17:00:00Z", "chief": chief_link,
                "lander": "Retry owner", "target": "main", "work": ["W1"],
                "prs": [{"url": "https://example.com/exports/pull/42", "head": "4d1c9e2", "base": "main"}],
                "state": "released",
            }),
        ))
        self.serve(prs={
            "https://example.com/exports/pull/42": {
                "state": "OPEN", "isDraft": False, "headRefOid": "4d1c9e2", "baseRefName": "main",
                "autoMergeRequest": None, "isInMergeQueue": False,
            },
        })
        self.assertEqual(self.run_record("status", "--stale-hours", "1000000", env=new_chief_env).returncode, 1)

        # move --takeover refuses while L2 is still released.
        move_blocked = self.run_record("move", "--chief", new_chief_link, "--takeover", env=new_chief_env)
        self.assertEqual(move_blocked.returncode, 1)
        self.assertIn("pending landing(s) L2", move_blocked.stderr)

        # --takeover on land refuses --to submitted, missing --to, and --work.
        land_submitted = self.run_record("land", "--landing", "L2", "--to", "submitted", "--takeover", env=new_chief_env)
        self.assertEqual(land_submitted.returncode, 1)
        self.assertIn("--to cancelling, withdrawn, or landed", land_submitted.stderr)
        self.refused("land", "--landing", "L2", "--to", "submitted", "--takeover",
                     message="--to cancelling, withdrawn, or landed")
        self.refused("land", "--landing", "L2", "--takeover",
                     message="--to cancelling, withdrawn, or landed")
        self.refused("land", "--work", "W1", "--takeover",
                     message="--to cancelling, withdrawn, or landed")

        # Normal land without --takeover from a non-chief thread is refused.
        land_no_takeover = self.run_record("land", "--landing", "L2", "--to", "cancelling",
                                           "--note", "Coordinator takeover", env=new_chief_env)
        self.assertEqual(land_no_takeover.returncode, 1)
        self.assertIn("not the program's coordinator", land_no_takeover.stderr)

        # Takeover sequence: fence to cancelling -> move still blocked -> withdraw on confirmed forge -> move -> status.
        land_cancel = self.run_record("land", "--landing", "L2", "--to", "cancelling",
                                      "--note", "Coordinator takeover", "--takeover", env=new_chief_env)
        self.assertEqual(land_cancel.returncode, 0, land_cancel.stderr)
        self.assertIn("references/landing.md#withdraw-a-release", land_cancel.stdout)

        move_still_blocked = self.run_record("move", "--chief", new_chief_link, "--takeover", env=new_chief_env)
        self.assertEqual(move_still_blocked.returncode, 1)
        self.assertIn("pending landing(s) L2", move_still_blocked.stderr)

        # Heartbeat from non-chief thread uses T3CODE_THREAD_ID automatically and exits not-chief.
        hb_other = self.run_record("status", "--heartbeat", "--stale-hours", "1000000", env=new_chief_env)
        self.assertEqual(hb_other.returncode, 0, hb_other.stderr)
        self.assertIn("heartbeat: not-chief", hb_other.stdout)

        land_withdraw = self.run_record("land", "--landing", "L2", "--to", "withdrawn",
                                        "--note", "Confirmed stopped", "--takeover", env=new_chief_env)
        self.assertEqual(land_withdraw.returncode, 0, land_withdraw.stderr)

        move_ok = self.run_record("move", "--chief", new_chief_link, "--takeover", env=new_chief_env)
        self.assertEqual(move_ok.returncode, 0, move_ok.stderr)
        self.assertIn("references/coordinator-move.md#after-either", move_ok.stdout)
        self.assertIn("force-publish", move_ok.stdout)
        self.assertNotIn("do not publish from this thread", move_ok.stdout)
        self.assertEqual(self.head()["chief"], new_chief_link)

        resumed_status = self.run_record("status", "--stale-hours", "1000000", env=new_chief_env)
        self.assertEqual(resumed_status.returncode, 0, resumed_status.stderr)

    def test_hosting_fragment_refusal_heartbeat_lifecycle_and_jit_pointers(self):
        # 1) init --hosting and grant --hosting refuse #no_universal_links (bare or angle-bracketed); legacy committed fragment loads and repairs.
        with tempfile.TemporaryDirectory() as tmp:
            for idx, bad_hosting in enumerate((
                "https://claude.ai/artifact/Demo#no_universal_links",
                "<https://claude.ai/artifact/Demo#no_universal_links>",
            )):
                bad_init = self.cli(
                    ["init", "--state", str(Path(tmp) / f"p{idx}.json"),
                     "--title", "T", "--goal", "G", "--chief", "C", "--request", "R",
                     "--hosting", bad_hosting],
                    env=GIT_ENV,
                )
                self.assertEqual(bad_init.returncode, 1)
                self.assertIn("must not include #no_universal_links", bad_init.stderr)

        for bad_hosting in (
            "https://claude.ai/artifact/Demo#no_universal_links",
            "<https://claude.ai/artifact/Demo#no_universal_links>",
        ):
            self.refused("grant", "--hosting", bad_hosting, message="must not include #no_universal_links")
        self.commit(lambda s: s.update(hosting="https://claude.ai/artifact/Demo#no_universal_links"))
        _, repaired, res_grant = self.event("grant", "--hosting", "https://claude.ai/artifact/Demo")
        self.assertEqual(repaired["hosting"], "https://claude.ai/artifact/Demo")
        self.assertIn("references/hosting.md#render-and-publish", res_grant.stdout)
        self.assertIn("prepare_sites.py --page", res_grant.stdout)
        self.assertIn("references/hosting.md#prepare-sites-output", res_grant.stdout)

        # 2) status --turn-end on done fails unless grant.heartbeat is cleared; works on legacy grantless records too.
        done_prog = program([outcome("A", "landed")])
        self.program.write(done_prog, "2026-11-15T13:00:00Z")
        self.serve(prs={"https://example.com/app/pull/A": {"state": "MERGED", "headRefOid": "aaaaaaa", "baseRefName": "main"}})
        self.run_record("status", "--stale-hours", "1000000")
        (self.program.folder / "command-center.next.html").replace(self.program.folder / "command-center.html")
        te_fail = self.run_record("status", "--turn-end", "--stale-hours", "1000000")
        self.assertEqual(te_fail.returncode, 1)
        self.assertIn("program is done but grant.heartbeat is not cleared", te_fail.stdout)
        self.assertIn("references/lifecycle.md#heartbeat", te_fail.stdout)

        # Clearing heartbeat on a legacy grantless record succeeds via the printed command and passes turn-end.
        self.event("grant", "--heartbeat", "None (program done)")
        staged = self.program.folder / "command-center.next.html"
        if staged.exists():
            staged.replace(self.program.folder / "command-center.html")
        te_pass = self.run_record("status", "--turn-end", "--stale-hours", "1000000")
        self.assertEqual(te_pass.returncode, 0, te_pass.stdout + te_pass.stderr)
        self.assertIn("turn-end: pass. Reminder: show user-facing times in local time", te_pass.stdout)
        self.assertIn("one-line acknowledgement", te_pass.stdout)

        # 3) Running owners transitioning 0 -> >0 prints re-enable cue once (F4 heartbeat does not swallow; F5 start records).
        wait_prog = program([outcome("A", "building", blocked="Waiting on login"), outcome("B", "planned")])
        wait_prog["grant"] = {
            "date": "2026-11-15", "source": "User", "start": "All", "resolve": "Reversible",
            "user": "Access", "heartbeat": "Every 10m, task T1",
        }
        self.program.write(wait_prog, "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "idle"}})
        wait_out = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertIn("buried blocker: A:", wait_out)
        self.assertIn("references/decisions.md#inbox-items", wait_out)
        self.assertNotIn("Re-read", wait_out, "status must not print an unconditional SKILL.md re-read banner")

        # F5: Starting a new owner from 0 running prints the cue AND records running=1 so next status does not repeat it.
        _, _, start_res = self.event("start", "--work", "B", "--owner", "Owner B", "--session", SESSION.format("B"))
        self.assertIn("heartbeat: running owners resumed (1)", start_res.stdout)
        self.assertIn("references/lifecycle.md#heartbeat", start_res.stdout)

        self.serve(threads={"thread:A": {"status": "running"}, "thread:B": {"status": "idle"}})
        after_start_status = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertNotIn("running owners resumed", after_start_status)

        # F4: Return to 0 running, then heartbeat wakes on 0 -> 1 without swallowing running; following status emits cue once.
        self.serve(threads={"thread:A": {"status": "idle"}, "thread:B": {"status": "idle"}})
        self.run_record("status", "--stale-hours", "1000000")
        self.serve(threads={"thread:A": {"status": "running"}, "thread:B": {"status": "idle"}})
        hb_wake = self.run_record("status", "--heartbeat", "--stale-hours", "1000000")
        self.assertIn("heartbeat: wake", hb_wake.stdout)
        resumed_out = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertIn("heartbeat: running owners resumed (1)", resumed_out)
        self.assertIn("enabled: true", resumed_out)
        self.assertIn("references/lifecycle.md#heartbeat", resumed_out)
        steady_out = self.run_record("status", "--stale-hours", "1000000").stdout
        self.assertNotIn("running owners resumed", steady_out)

        # Intervening status preserves heartbeat digest/notes so a quiet heartbeat stays quiet.
        hb_prog = program([outcome("A", "building")])
        self.program.write(hb_prog, "2026-11-15T13:00:00Z")
        self.serve(threads={"thread:A": {"status": "running"}})
        self.run_record("status", "--heartbeat", "--stale-hours", "1000000")
        self.run_record("status", "--stale-hours", "1000000")
        hb_quiet = self.run_record("status", "--heartbeat", "--stale-hours", "1000000")
        self.assertIn("heartbeat: quiet", hb_quiet.stdout)

        # 4) F12: Derive every JIT reference anchor from record.py ref() calls + ITEM_REFS and verify headings exist.
        ref_dir = Path(__file__).resolve().parents[1] / "references"
        refs = set(record.ITEM_REFS.values())
        tree = ast.parse(Path(record.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "ref":
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    anchor = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else None
                    refs.add((node.args[0].value, anchor))
        self.assertGreaterEqual(len(refs), 10)
        for filename, anchor in refs:
            target = ref_dir / filename
            self.assertTrue(target.is_file(), f"missing reference {target}")
            if anchor is not None:
                headings = {
                    re.sub(r"[^a-z0-9 _-]", "", line.lstrip("#").strip().lower()).replace(" ", "-")
                    for line in target.read_text().splitlines() if line.startswith("#")
                }
                self.assertIn(anchor, headings, f"{filename} missing heading anchor #{anchor}")

    def test_standing_approvals_remember_list_and_revoke(self):
        # --remember requires --covers and --picks; companion flags without --remember (even empty) are refused.
        self.refused("answer", "--decision", "W6-D1", "--option", "1", "--source", "User msg",
                     "--remember", "Rule without covers", message="requires --covers and --picks")
        self.refused("answer", "--decision", "W6-D1", "--option", "1", "--source", "User msg",
                     "--covers", "", message="require --remember")

        # Empty explicit ID and timestamp-formatted --expires are refused.
        self.refused("approval", "--add", "--id", "   ", "--source", "User", "--text", "Rule",
                     "--covers", "scope", "--picks", "pick", message="non-empty string")
        self.refused("approval", "--add", "--source", "User", "--text", "Rule",
                     "--covers", "scope", "--picks", "pick", "--expires", "2099-12-31T23:59:59Z",
                     message="calendar date YYYY-MM-DD")

        # Answer + remember records the standing approval in program.json in the same commit with auto-ID A1.
        _, after, res = self.event(
            "answer", "--decision", "W6-D1", "--option", "1", "--source", "User msg: always use browse",
            "--remember", "Owners drive signed-in Chrome via browse and hand off only for 2FA",
            "--covers", "console clicks", "--picks", "Use browse on signed-in Chrome",
            "--expires", "2099-12-31",
        )
        self.assertIn("recorded standing approval A1", res.stdout)
        self.assertTrue(any(row["id"] == "A1" and row["covers"] == "console clicks" for row in after["approvals"]))

        # Duplicate explicit ID is refused.
        self.refused("approval", "--add", "--id", "A1", "--source", "User", "--text", "Dup",
                     "--covers", "dup", "--picks", "dup", message="duplicate")

        # Add A2 (active) and an expired approval via CLI and verify --list prints active text only.
        self.event(
            "approval", "--add", "--source", "User msg 2", "--text", "Second rule",
            "--covers", "second", "--picks", "second",
        )
        self.event(
            "approval", "--add", "--id", "A-EXP", "--source", "Old msg", "--text", "Expired rule",
            "--covers", "old", "--picks", "old", "--expires", "2020-01-01",
        )
        listed = self.cli([
            "approval", "--list", "--state", str(self.program.source),
        ], check=True)
        self.assertIn("A1: covers=console clicks | picks=Use browse on signed-in Chrome", listed.stdout)
        self.assertIn("A2: covers=second | picks=second", listed.stdout)
        self.assertNotIn("A-EXP", listed.stdout)

        # Revoke marks A1 with a revoked timestamp (retained in program.json), hides it from --list,
        # refuses double-revoke, and never reuses A1 when allocating the next auto-ID (A3).
        _, after_rev, _ = self.event("approval", "--revoke", "A1")
        revoked_a1 = next(row for row in after_rev["approvals"] if row["id"] == "A1")
        self.assertIn("revoked", revoked_a1)
        self.refused("approval", "--revoke", "A1", message="already revoked")
        self.refused("approval", "--revoke", "A-NOPE", message="no approval A-NOPE")

        listed_after = self.cli([
            "approval", "--list", "--state", str(self.program.source),
        ], check=True)
        self.assertNotIn("A1:", listed_after.stdout)
        self.assertIn("A2:", listed_after.stdout)

        _, after_next, _ = self.event(
            "approval", "--add", "--source", "User msg 3", "--text", "Third rule",
            "--covers", "third", "--picks", "third",
        )
        self.assertTrue(any(row["id"] == "A3" for row in after_next["approvals"]))

    def test_move_transfers_chief_and_live_owner_routes_without_publish_prompt(self):
        new_chief = SESSION.format("new-chief")
        _, after, result = self.event("move", "--chief", new_chief)
        self.assertEqual(after["chief"], new_chief)
        for row in after["work"]:
            if row["state"] not in {"landed", "done", "scrapped"} and "owner" in row:
                self.assertEqual(row["owner"]["route"], "`t3_thread_send` to the coordinator")
        self.assertIn("do not publish from this thread", result.stdout)
        self.assertNotIn("Publish ", result.stdout)

    def test_move_refuses_pending_landing_release(self):
        self.commit(ready)
        _, _, _ = self.event("land", "--work", "W1")
        self.refused("move", "--chief", SESSION.format("new-chief"), message="pending landing")

    def test_report_followups_trigger_runnable_until_routed_by_discovery(self):
        report_file = self.program.folder / "reports" / "W1.md"
        report_file.parent.mkdir(parents=True, exist_ok=True)
        report_file.write_text(
            "```json\n"
            + json.dumps({
                "outcome": "W1",
                "state": "in-review",
                "followups": [
                    {
                        "id": "W1-F1",
                        "text": "Shared retry helper also swallows timeout errors in W2",
                        "evidence": "retry.py:42",
                        "impact": "unrelated",
                    }
                ],
            })
            + "\n```\n\nDeferred out-of-scope finding.\n"
        )
        _, after, result = self.event("report", "--work", "W1")
        self.assertIn("followups W1-F1", result.stdout)
        entry = next(row for row in after["discoveries"] if row.get("id") == "W1-F1")
        self.assertEqual((entry["status"], entry["route"], entry["impact"]), ("open", "pending", "unrelated"))
        found = assess(after, "2026-11-02T18:00:00Z", {})
        self.assertEqual(found["verdict"], "runnable")
        self.assertTrue(any(e["kind"] == "route discovery" and e["id"] == "W1-F1" for e in found["runnable"]))

        # Idempotent re-report, then route, then escalate impact with a held PR thread -> reopens + pending reply.
        _, _, repeat_res = self.event("report", "--work", "W1")
        self.assertIn("already recorded", repeat_res.stdout)
        self.refused("discovery", "--id", "W1-F1", "--route", "pending", message="concrete destination")
        _, routed, _ = self.event("discovery", "--id", "W1-F1", "--route", "Snip #1")
        self.assertEqual(next(r for r in routed["discoveries"] if r.get("id") == "W1-F1")["status"], "routed")
        self.refused("discovery", "--id", "W1-F1", "--route", "Again", message="already routed")

        report_file.write_text("```json\n" + json.dumps({
            "outcome": "W1", "state": "in-review",
            "followups": [{"id": "W1-F1", "text": "Shared retry helper also swallows timeout errors in W2",
                           "impact": "shared-contract", "thread": "PRRT_1"}],
        }) + "\n```\n")
        _, esc, esc_res = self.event("report", "--work", "W1")
        f1 = next(r for r in esc["discoveries"] if r.get("id") == "W1-F1")
        self.assertEqual((f1["status"], f1["impact"], f1["thread"], f1["reply"]), ("open", "shared-contract", "PRRT_1", "pending"))
        self.assertIn("reopened", esc_res.stdout)
        _, rerouted, reroute_res = self.event("discovery", "--id", "W1-F1", "--route", "Sent to W2 owner")
        self.assertIn("--reply-sent", reroute_res.stdout)
        self.assertTrue(any(e["kind"] == "send deferred reply" and e["id"] == "W1-F1"
                            for e in assess(rerouted, "2026-11-02T18:05:00Z", {})["runnable"]))
        _, sent, _ = self.event("discovery", "--id", "W1-F1", "--reply-sent")
        self.assertFalse(any(e["kind"] == "send deferred reply" and e["id"] == "W1-F1"
                             for e in assess(sent, "2026-11-02T18:06:00Z", {})["runnable"]))

        # Conflicting followup ID from another owner is refused; coordinator --add works both open and routed.
        w2_report = self.program.folder / "reports" / "W2.md"
        w2_report.write_text("```json\n" + json.dumps({
            "outcome": "W2", "state": "in-review",
            "followups": [{"id": "W1-F1", "text": "Different finding colliding on ID"}],
        }) + "\n```\n")
        self.refused("report", "--work", "W2", message="already belongs to another discovery")
        _, opened, _ = self.event("discovery", "--add", "--origin", "PR #10 review", "--text", "Needs routing", "--impact", "unrelated")
        auto_d = next(r for r in opened["discoveries"] if r["text"] == "Needs routing")
        self.assertTrue(auto_d["id"].startswith("D"))
        _, added, _ = self.event("discovery", "--add", "--id", "D99", "--origin", "PR #10 review",
                                 "--text", "Clean up flag", "--impact", "unrelated", "--route", "Snip #42")
        self.assertEqual(next(r for r in added["discoveries"] if r.get("id") == "D99")["status"], "routed")

        # Delayed owner report on landed work keeps work landed while ingesting followups; direct mutations refuse.
        self.commit(lambda s: (
            work(s, "W1").update(state="landed"),
            [layer.update(status="merged") for layer in work(s, "W1")["layers"]],
        ))
        self.refused("work", "--id", "W1", "--scrap", message="already landed")
        self.refused("work", "--id", "W1", "--status", "building", message="already landed")
        self.refused("work", "--id", "W1", "--rebase-onto", "main", message="already landed")
        report_file.write_text("```json\n" + json.dumps({"outcome": "W1", "state": "building"}) + "\n```\n")
        self.refused("report", "--work", "W1", message="already landed")
        report_file.write_text("```json\n" + json.dumps({
            "outcome": "W1", "state": "ready",
            "followups": [{"id": "W1-F77", "text": "Delayed retry timeout", "impact": "shared-contract", "thread": "PRRT_77"}],
        }) + "\n```\n")
        _, delayed, delayed_res = self.event("report", "--work", "W1")
        self.assertEqual(work(delayed, "W1")["state"], "landed")
        self.assertIn("ingested delayed followups only", delayed_res.stdout)
        f77 = next(r for r in delayed["discoveries"] if r.get("id") == "W1-F77")
        self.assertEqual((f77["status"], f77["reply"], f77["thread"]), ("open", "pending", "PRRT_77"))

    def test_gh_pr_graphql_and_cancelling_withdrawal_fence(self):
        # 1. gh_pr uses GraphQL with explicit --hostname for github.com (even under GH_HOST) and GHE.
        gh_url = "https://github.com/org/repo/pull/42"
        ghe_url = "https://ghe.example.com/org/repo/pull/7"
        self.serve(prs={
            gh_url: {"state": "OPEN", "isDraft": False, "headRefOid": "a" * 40, "baseRefName": "main",
                     "autoMergeRequest": None, "isInMergeQueue": False},
            ghe_url: {"state": "OPEN", "isDraft": False, "headRefOid": "b" * 40, "baseRefName": "main",
                      "autoMergeRequest": None, "isInMergeQueue": True},
        })
        old_env = {key: os.environ.get(key) for key in ("PATH", "RECORD_FIXTURES", "GH_HOST")}
        try:
            os.environ["PATH"] = f"{self.bin}{os.pathsep}{old_env['PATH'] or ''}"
            os.environ["RECORD_FIXTURES"] = str(self.fixtures)
            os.environ["GH_HOST"] = "example.invalid"
            pr_gh = gh_pr(gh_url)
            self.assertEqual((pr_gh["state"], pr_gh["isInMergeQueue"], pr_gh["autoMergeRequest"]), ("OPEN", False, None))
            self.assertIs(gh_pr(ghe_url)["isInMergeQueue"], True)
        finally:
            for key, val in old_env.items():
                os.environ.pop(key, None) if val is None else os.environ.__setitem__(key, val)

        # 2. Monotonic cancelling fence + definite forge verification + partial-merge withdrawal.
        def two_ready(state):
            ready(state)
            work(state, "W1")["layers"][0]["url"] = "https://github.com/org/exports/pull/101"
            work(state, "W1")["layers"][1]["url"] = "https://github.com/org/exports/pull/102"
            work(state, "W4").update(
                state="ready", finishLine="land", owner=copy.deepcopy(work(state, "W1")["owner"]),
                layers=[{"id": "W4-L1", "branch": "progress", "status": "ready",
                         "url": "https://github.com/org/exports/pull/103", "head": "abc1234", "base": "main"}],
            )
        self.commit(two_ready)
        _, rel, _ = self.event("land", "--work", "W1", "--work", "W4", "--lander", "Retry owner")
        lid = rel["landings"][-1]["id"]
        self.event("land", "--landing", lid, "--to", "submitted")
        self.refused("land", "--landing", lid, "--to", "withdrawn", "--note", "Skip fence", message="move it to --to cancelling first")
        self.event("land", "--landing", lid, "--to", "cancelling", "--note", "Cancel release")
        self.refused("land", "--landing", lid, "--to", "submitted", message="is cancelling")
        self.refused("move", "--chief", SESSION.format("chief-2"), message="pending landing")

        w1_l = work(self.head(), "W1")["layers"]
        base_prs = {
            w1_l[0]["url"]: {"state": "OPEN", "isDraft": False, "headRefOid": w1_l[0]["head"], "baseRefName": w1_l[0]["base"],
                             "autoMergeRequest": None, "isInMergeQueue": False},
            w1_l[1]["url"]: {"state": "OPEN", "isDraft": False, "headRefOid": w1_l[1]["head"], "baseRefName": w1_l[1]["base"],
                             "autoMergeRequest": None, "isInMergeQueue": False},
            "https://github.com/org/exports/pull/103": {"state": "OPEN", "isDraft": False, "headRefOid": "abc1234", "baseRefName": "main",
                                                        "autoMergeRequest": None, "isInMergeQueue": False},
        }
        # Missing facts, armed auto-merge (including empty dict {}), or merge queue all block withdrawal.
        self.serve(prs={u: {k: v for k, v in p.items() if k != "isInMergeQueue"} for u, p in base_prs.items()})
        self.refused("land", "--landing", lid, "--to", "withdrawn", "--note", "Incomplete", message="missing definite auto-merge")
        self.serve(prs={**base_prs, "https://github.com/org/exports/pull/103": {**base_prs["https://github.com/org/exports/pull/103"], "autoMergeRequest": {}}})
        self.refused("land", "--landing", lid, "--to", "withdrawn", "--note", "Empty dict armed", message="auto-merge")
        self.serve(prs={**base_prs, "https://github.com/org/exports/pull/103": {**base_prs["https://github.com/org/exports/pull/103"], "isInMergeQueue": True}})
        self.refused("land", "--landing", lid, "--to", "withdrawn", "--note", "Queued", message="merge-queue")

        # Partial merge: W1 merged (at updated head), W4 closed without merge -> W1 lands with observed head,
        # W4 lapses out of ready (blocking stale re-release), landing withdraws, and move unblocks!
        merged_head = "9999999" + "a" * 33
        partial_prs = {
            **base_prs,
            w1_l[0]["url"]: {**base_prs[w1_l[0]["url"]], "state": "MERGED", "headRefOid": merged_head},
            w1_l[1]["url"]: {**base_prs[w1_l[1]["url"]], "state": "MERGED"},
            "https://github.com/org/exports/pull/103": {**base_prs["https://github.com/org/exports/pull/103"], "state": "CLOSED"},
        }
        self.serve(prs=partial_prs)
        _, after_partial, partial_res = self.event("land", "--landing", lid, "--to", "withdrawn", "--note", "W1 merged, W4 closed")
        self.assertEqual(after_partial["landings"][-1]["state"], "withdrawn")
        self.assertEqual(work(after_partial, "W1")["state"], "landed")
        self.assertEqual(work(after_partial, "W1")["layers"][0]["head"], merged_head)
        self.assertEqual(work(after_partial, "W4")["state"], "in-review")
        self.assertEqual(work(after_partial, "W4")["layers"][0]["status"], "closed")
        self.assertIn("partially merged before cancellation", partial_res.stdout)
        self.refused("land", "--work", "W4", message="not ready to land")
        self.event("move", "--chief", SESSION.format("chief-2"))

        # 3. Withdrawing a two-layer stack with a closed parent + open child withdraws cleanly (lapsing readiness)
        #    and withdrawing a reopened PR updates status from closed back to open (without restoring readiness).
        self.commit(two_ready)
        _, rel_stack, _ = self.event("land", "--work", "W1")
        lid_stack = rel_stack["landings"][-1]["id"]
        self.event("land", "--landing", lid_stack, "--to", "cancelling", "--note", "Parent PR closed")
        w1_s = work(self.head(), "W1")["layers"]
        self.serve(prs={
            w1_s[0]["url"]: {"state": "CLOSED", "isDraft": False, "headRefOid": w1_s[0]["head"], "baseRefName": w1_s[0]["base"],
                             "autoMergeRequest": None, "isInMergeQueue": False},
            w1_s[1]["url"]: {"state": "OPEN", "isDraft": False, "headRefOid": w1_s[1]["head"], "baseRefName": w1_s[1]["base"],
                             "autoMergeRequest": None, "isInMergeQueue": False},
        })
        _, stack_after, stack_res = self.event("land", "--landing", lid_stack, "--to", "withdrawn", "--note", "Stopped stack")
        self.assertEqual(stack_after["landings"][-1]["state"], "withdrawn")
        self.assertEqual(work(stack_after, "W1")["state"], "in-review")
        self.assertIn("settle by hand", stack_res.stdout)
        self.event("move", "--chief", SESSION.format("chief-3"))

        _, rel_reopen, _ = self.event("land", "--work", "W4")
        lid_reopen = rel_reopen["landings"][-1]["id"]
        self.event("land", "--landing", lid_reopen, "--to", "cancelling", "--note", "Closed then reopened")
        self.serve(prs={"https://github.com/org/exports/pull/103": {**base_prs["https://github.com/org/exports/pull/103"], "state": "CLOSED"}})
        self.event("status")
        self.assertEqual(work(self.head(), "W4")["layers"][0]["status"], "closed")
        self.serve(prs={"https://github.com/org/exports/pull/103": {**base_prs["https://github.com/org/exports/pull/103"], "state": "OPEN"}})
        _, reopened_after, _ = self.event("land", "--landing", lid_reopen, "--to", "withdrawn", "--note", "Reopened PR stopped")
        self.assertEqual(reopened_after["landings"][-1]["state"], "withdrawn")
        self.assertEqual(work(reopened_after, "W4")["layers"][0]["status"], "open")
        self.assertEqual(work(reopened_after, "W4")["state"], "in-review")

        # 4. land --to landed records observed merged head and clears unknownReason; open landing hold stays held.
        self.commit(lambda s: work(s, "W4").update(
            state="ready", layers=[{**work(s, "W4")["layers"][0], "status": "ready"}],
        ))
        _, rel_w4, _ = self.event("land", "--work", "W4")
        lid_w4 = rel_w4["landings"][-1]["id"]
        self.event("work", "--id", "W4", "--status", "unknown", "--unknown-reason", "Forge read failed")
        w4_merged_head = "8888888" + "b" * 33
        self.serve(prs={"https://github.com/org/exports/pull/103": {
            **base_prs["https://github.com/org/exports/pull/103"], "state": "MERGED", "headRefOid": w4_merged_head,
        }})
        _, landed_w4, _ = self.event("land", "--landing", lid_w4, "--to", "landed")
        self.assertEqual(work(landed_w4, "W4")["state"], "landed")
        self.assertEqual(work(landed_w4, "W4")["layers"][0]["head"], w4_merged_head)
        self.assertNotIn("unknownReason", work(landed_w4, "W4"))
        self.assertEqual(landed_w4["landings"][-1]["state"], "landed")

        # Open landing hold fails closed on status (does not auto-detach the hold).
        self.commit(two_ready)
        cur_hold = self.head()
        cur_hold["decisions"].append({
            "id": "W4-D30", "question": "Compliance sign-off?", "date": "2026-11-02T19:10:00Z",
            "source": "Coordinator", "status": "open",
            "options": [{"label": "Approve", "effect": "Land", "recommended": True, "reversible": True},
                        {"label": "Hold", "effect": "Wait", "reversible": True}],
            "blocks": [{"id": "W4", "phase": "landing"}],
        })
        self.program.write(cur_hold, "2026-11-02T19:10:00Z")
        self.serve(prs={"https://github.com/org/exports/pull/103": {**base_prs["https://github.com/org/exports/pull/103"], "state": "MERGED"}})
        _, after_hold, hold_res = self.event("status")
        self.assertEqual(work(after_hold, "W4")["state"], "ready")
        self.assertEqual(decision(after_hold, "W4-D30")["blocks"], [{"id": "W4", "phase": "landing"}])
        self.assertIn("settle by hand", hold_res.stdout)

    def test_init_default_layout_excludes_and_rejects_project_repos(self):
        with tempfile.TemporaryDirectory() as sandbox:
            root = Path(sandbox)
            xdg = root / "xdg-state"
            env = {**GIT_ENV, "XDG_STATE_HOME": str(xdg)}
            created = self.cli([
                "init",
                "--title", "2025-02-07 Payments v2!", "--goal", "Ship retries",
                "--chief", SESSION.format("chief"), "--request", "Ship retries cleanly",
            ], env=env)
            self.assertEqual(created.returncode, 0, created.stderr)
            state_line = next(line for line in created.stdout.splitlines() if line.startswith("state: "))
            state_file = Path(state_line.removeprefix("state: ").strip())
            self.assertEqual(state_file.name, "program.json")
            self.assertEqual(state_file.parent.name, "record")
            container_name = state_file.parent.parent.name
            self.assertTrue(container_name.endswith("-2025-02-07-payments-v2"), container_name)
            self.assertNotEqual(container_name[:10], "2025-02-07")
            self.assertEqual(state_file.parent.parent.parent, xdg / "coordinator" / "programs")
            (state_file.parent / "reports" / "W1.md").write_text("report\n")
            (state_file.parent / "command-center.html").write_text("page\n")
            status = subprocess.run(["git", "-C", str(state_file.parent), "status", "--porcelain"],
                                    capture_output=True, text=True, check=True, env=env).stdout.strip()
            self.assertEqual(status, "")

            # Reject program folders inside an existing project repo, its root, a linked worktree,
            # a symlink pointing into a project repo, a bare repo, .git metadata, or a repo with staged deletions.
            project = root / "project"
            project.mkdir()
            subprocess.run(["git", "-C", str(project), "init", "-q"], check=True, env=env)
            (project / "README.md").write_text("hi\n")
            subprocess.run(["git", "-C", str(project), "add", "README.md"], check=True, env=env)
            subprocess.run(["git", "-C", str(project), "commit", "-q", "-m", "init"], check=True, env=env)
            worktree = root / "project-wt"
            subprocess.run(["git", "-C", str(project), "worktree", "add", "-q", "-b", "wt", str(worktree)],
                           check=True, env=env)
            (project / "subdir").mkdir()
            alias = root / "outside-alias"
            alias.symlink_to(project / "subdir")
            bare = root / "bare.git"
            subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, env=env)
            staged_del = root / "staged-all-del"
            staged_del.mkdir()
            subprocess.run(["git", "-C", str(staged_del), "init", "-q"], check=True, env=env)
            (staged_del / "README.md").write_text("hi\n")
            subprocess.run(["git", "-C", str(staged_del), "add", "README.md"], check=True, env=env)
            subprocess.run(["git", "-C", str(staged_del), "commit", "-q", "-m", "init"], check=True, env=env)
            subprocess.run(["git", "-C", str(staged_del), "rm", "-q", "README.md"], check=True, env=env)
            for bad, snippet in (
                (project / "nested" / "program.json", "inside git repository"),
                (project / "program.json", "tracked files"),
                (worktree / "program.json", "linked git worktree"),
                (worktree / "sub" / "program.json", "inside git repository"),
                (alias / "program.json", "inside git repository"),
                (bare / "program.json", "inside git repository"),
                (project / ".git" / "sub" / "program.json", "inside git repository"),
                (staged_del / "program.json", "committed files"),
            ):
                refused = self.cli([
                    "init", "--state", str(bad),
                    "--title", "Bad", "--goal", "Reject", "--chief", SESSION.format("chief"), "--request", "Reject",
                ], env=env)
                self.assertEqual(refused.returncode, 1, f"expected refusal for {bad}")
                self.assertIn(snippet, refused.stderr)
                self.assertFalse(bad.exists())
            for untouched in (project, worktree, project / "subdir", bare, staged_del):
                self.assertFalse((untouched / "reports").exists(), f"unexpected reports/ in {untouched}")
            conflicting = self.cli([
                "init", "--state", str(root / "custom" / "program.json"), "--slug", "",
                "--title", "Bad", "--goal", "Reject", "--chief", SESSION.format("chief"), "--request", "Reject",
            ], env=env)
            self.assertEqual(conflicting.returncode, 1)
            self.assertIn("only when --state is omitted", conflicting.stderr)
            ceiling_refused = self.cli([
                "init", "--state", str(project / "subdir" / "program.json"),
                "--title", "Bad", "--goal", "Reject", "--chief", SESSION.format("chief"), "--request", "Reject",
            ], env={**env, "GIT_CEILING_DIRECTORIES": str(project)})
            self.assertEqual(ceiling_refused.returncode, 1)
            self.assertIn("inside git repository", ceiling_refused.stderr)
            # Exported GIT_DIR/GIT_WORK_TREE for an unrelated repo must not hijack init's git writes.
            exclude_before = (project / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            isolated = self.cli([
                "init", "--state", str(root / "isolated" / "program.json"),
                "--title", "Isolated", "--goal", "Stay isolated", "--chief", SESSION.format("chief"), "--request", "Stay isolated",
            ], env={**env, "GIT_DIR": str(project / ".git"), "GIT_WORK_TREE": str(project)})
            self.assertEqual(isolated.returncode, 0, isolated.stderr)
            self.assertEqual((project / ".git" / "info" / "exclude").read_text(encoding="utf-8"), exclude_before)
            self.assertTrue((root / "isolated" / ".git").is_dir())

    def test_programs_lists_containers_with_prune_readiness(self):
        with tempfile.TemporaryDirectory() as sandbox:
            programs = Path(sandbox) / "programs"
            env = {**GIT_ENV}
            def run_init(slug, title, goal):
                res = self.cli([
                    "init", "--root", str(programs), "--slug", slug,
                    "--title", title, "--goal", goal, "--chief", SESSION.format("chief"), "--request", goal,
                ], env=env)
                self.assertEqual(res.returncode, 0, res.stderr)
                line = next(l for l in res.stdout.splitlines() if l.startswith("state: "))
                return Path(line.removeprefix("state: ").strip())

            def list_json():
                listed = self.cli(
                    ["programs", "--root", str(programs), "--json"],
                    check=True, env=env,
                )
                return {item["title"]: item for item in json.loads(listed.stdout)["programs"]}

            run_init("empty", "Empty", "Fresh")

            done_state = run_init("finished", "Finished", "Shipped")
            done_container = done_state.parent.parent
            self.cli([
                "work", "--state", str(done_state),
                "--id", "W1", "--add", "--title", "One", "--repo", "org/repo", "--finish-line", "land",
            ], check=True, env=env)
            self.cli([
                "work", "--state", str(done_state), "--id", "W1", "--scrap",
            ], check=True, env=env)
            # Active heartbeat ID blocks pruning until recorded cleared.
            self.cli([
                "grant", "--state", str(done_state),
                "--source", "User msg 1", "--start", "All outcomes", "--resolve", "Reversible choices",
                "--user", "Merges", "--heartbeat", "10m task T1",
            ], check=True, env=env)
            by_title = list_json()
            self.assertFalse(by_title["Empty"]["readyToPrune"])
            self.assertFalse(by_title["Finished"]["readyToPrune"])
            self.assertIn("heartbeat=10m task T1", by_title["Finished"]["keepReasons"])

            # Clear automation and add a clean sibling site/ git checkout -> ready to prune.
            self.cli([
                "grant", "--state", str(done_state),
                "--heartbeat", "None (program done)",
            ], check=True, env=env)
            site_dir = done_container / "site"
            site_dir.mkdir()
            subprocess.run(["git", "-C", str(site_dir), "init", "-q"], check=True, env=env)
            (site_dir / "index.html").write_text("ok\n")
            subprocess.run(["git", "-C", str(site_dir), "add", "index.html"], check=True, env=env)
            subprocess.run(["git", "-C", str(site_dir), "commit", "-q", "-m", "site"], check=True, env=env)
            by_title = list_json()
            self.assertTrue(by_title["Finished"]["readyToPrune"])
            self.assertTrue(by_title["Finished"]["hasSite"])
            self.assertEqual(by_title["Finished"]["keepReasons"], [])
            self.assertEqual(by_title["Finished"]["heartbeat"], "None (program done)")

            # Dirty sibling site/ checkout flips readyToPrune to False.
            (site_dir / "index.html").write_text("edited\n")
            self.assertFalse(list_json()["Finished"]["readyToPrune"])
            self.assertIn("site-dirty", list_json()["Finished"]["keepReasons"])
            text_site_dirty = self.cli(
                ["programs", "--root", str(programs)],
                check=True, env=env,
            ).stdout
            self.assertIn("prune=keep | site | site-dirty", text_site_dirty)
            (site_dir / "index.html").write_text("ok\n")

            # Unexpected extra file directly in container blocks pruning.
            extra = done_container / "notes.txt"
            extra.write_text("keep me\n")
            item = list_json()["Finished"]
            self.assertFalse(item["readyToPrune"])
            self.assertIn("extra=notes.txt", item["keepReasons"])
            extra.unlink()

            # Uncommitted asset outside program.json in record/ blocks pruning.
            files_dir = done_state.parent / "files"
            files_dir.mkdir()
            untracked_pic = files_dir / "draft.png"
            untracked_pic.write_bytes(b"\x89PNG")
            item = list_json()["Finished"]
            self.assertFalse(item["readyToPrune"])
            self.assertIn("record-dirty", item["keepReasons"])
            untracked_pic.unlink()

            # Deleted working copy of program.json is still discovered via HEAD and marked dirty.
            saved_text = done_state.read_text()
            done_state.unlink()
            item = list_json()["Finished"]
            self.assertFalse(item["readyToPrune"])
            self.assertIn("record-dirty", item["keepReasons"])
            done_state.write_text(saved_text)

            # Requested pr-review outcome at ready state requires recorded teardown before prune=ready,
            # and accepts a clean reopened site/.sites-checkout (rejecting dirty edits inside it).
            pr_state = run_init("pr-review-done", "PR Ready", "Open PR")
            pr_container = pr_state.parent.parent
            self.cli([
                "work", "--state", str(pr_state),
                "--id", "W1", "--add", "--title", "One", "--repo", "org/repo", "--finish-line", "pr-review",
            ], check=True, env=env)
            self.cli([
                "start", "--state", str(pr_state),
                "--work", "W1", "--owner", "PR owner", "--session", SESSION.format("w1"),
            ], check=True, env=env)
            (pr_state.parent / "reports" / "W1.md").write_text(
                "```json\n" + json.dumps({
                    "outcome": "W1", "state": "ready",
                    "layers": [{"id": "W1-L1", "branch": "feat/w1", "status": "ready",
                                "url": "https://github.com/org/repo/pull/1", "head": "aaaaaaa", "base": "main"}],
                }) + "\n```\n"
            )
            self.cli([
                "report", "--state", str(pr_state), "--work", "W1",
            ], check=True, env=env)
            pr_item = list_json()["PR Ready"]
            self.assertEqual(pr_item["verdict"], "done")
            self.assertFalse(pr_item["allTerminal"])
            self.assertFalse(pr_item["readyToPrune"])
            self.assertIn("heartbeat=unset", pr_item["keepReasons"])

            # Ambiguous None-prefixed automation text stays keep; exact None (<reason>) clears it.
            self.cli([
                "grant", "--state", str(pr_state),
                "--source", "User msg 2", "--start", "All", "--resolve", "Reversible", "--user", "Merges",
                "--heartbeat", "None? old task still needs checking",
            ], check=True, env=env)
            self.assertFalse(list_json()["PR Ready"]["readyToPrune"])

            self.cli([
                "grant", "--state", str(pr_state),
                "--heartbeat", "None (program done)",
            ], check=True, env=env)
            reopened = pr_container / "site" / ".sites-checkout"
            reopened.mkdir(parents=True)
            subprocess.run(["git", "-C", str(reopened), "init", "-q"], check=True, env=env)
            (reopened / "index.html").write_text("ok\n")
            subprocess.run(["git", "-C", str(reopened), "add", "index.html"], check=True, env=env)
            subprocess.run(["git", "-C", str(reopened), "commit", "-q", "-m", "reopen"], check=True, env=env)
            self.assertTrue(list_json()["PR Ready"]["readyToPrune"])
            (reopened / "index.html").write_text("dirty\n")
            self.assertIn("site-dirty", list_json()["PR Ready"]["keepReasons"])

            # Active program with a recorded running owner reports verdict=working (via recorded_threads).
            active_state = run_init("active-run", "Active", "Running")
            self.cli([
                "work", "--state", str(active_state),
                "--id", "W1", "--add", "--title", "One", "--repo", "org/repo", "--finish-line", "land",
            ], check=True, env=env)
            self.cli([
                "start", "--state", str(active_state),
                "--work", "W1", "--owner", "Worker", "--session", SESSION.format("w2"),
            ], check=True, env=env)
            data = json.loads(active_state.read_text())
            data["work"][0]["owner"]["seen"] = {"state": "running", "at": data["work"][0]["checkedAt"]}
            active_state.write_text(json.dumps(data, indent=2) + "\n")
            subprocess.run(["git", "-C", str(active_state.parent), "add", "program.json"], check=True, env=env)
            subprocess.run(["git", "-C", str(active_state.parent), "commit", "-q", "-m", "seen running"], check=True, env=env)
            active_item = list_json()["Active"]
            self.assertEqual(active_item["verdict"], "working")
            self.assertFalse(active_item["readyToPrune"])


if __name__ == "__main__":
    unittest.main()
