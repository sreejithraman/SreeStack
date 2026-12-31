"""Exercise native delivery leases and the turn-end gate through the CLI."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from dashboard_fixture import GIT_ENV, Program, content_name, require_binary


AT = "2026-12-08T01:30:00Z"


def outcome(identity, state="done"):
    row = dict(id=identity, title=f"Work {identity}", kind="support", repo="example/app", state=state, checkedAt=AT)
    if state == "planned":
        row["blocked"] = "Waiting on field testing"
    return row


def question():
    return dict(id="D1", question="Hold?", source="Owner", date=AT, status="open", blocks=[])


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Updates(unittest.TestCase):
    def setUp(self):
        self.binary = require_binary()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        config = home / ".config/sreestack"
        config.mkdir(parents=True)
        (config / "inbox-host").write_text("box.demo.ts.net")
        self.env = {**GIT_ENV, "HOME": str(home), "XDG_STATE_HOME": str(home),
                    "T3CODE_CLI_PATH": str(home / "no-thread-cli")}
        self.container = home / "coordinator/programs/example"
        self.program = Program(self.container / "record")
        self.state = dict(title="App", goal="Launch", chief="t3-thread://v2/env/ops", request=dict(text="Build"),
                          next="Start", work=[], decisions=[], hosting="https://box.demo.ts.net:10443",
                          grant=dict(date=AT, heartbeat="None (program done)"))
        self.task = dict(boundThreadId="pin", scheduledTaskId="schedule", enabled=False,
                         sendMode="queue", freshSession=False, schedule=dict(type="interval"))
        self.commit()

    def commit(self):
        self.program.write(self.state, AT)

    def cli(self, *args, caller="ops", stdin=None, ok=True):
        cmd = [self.binary, *args, "--state", self.program.source]
        result = subprocess.run(cmd, input=stdin, text=True, capture_output=True, timeout=30,
                                env={**self.env, "T3CODE_THREAD_ID": caller})
        self.assertEqual(result.returncode == 0, ok, (args, result.stderr))
        return result.stdout

    def bind(self, caller="pin", ok=True, **options):
        self.cli("updates", "bind", caller=caller, stdin=json.dumps(self.task | options), ok=ok)

    def action(self, command, *args, caller="ops", ok=True):
        raw = self.cli("updates", command, *args, caller=caller, ok=ok)
        return json.loads(raw) if ok else None

    def read(self):
        return self.action("read", caller="pin")

    def confirm(self, batch):
        return self.action("confirm", "--token", batch["token"])

    def turn_end(self, passes=True):
        data = json.loads(self.cli("status", "--turn-end", "--json", ok=passes))
        self.assertEqual(data["passes"], passes, data)
        return data

    def test_only_fresh_distinct_ensemble_with_a_paused_bound_task(self):
        for change in (dict(enabled=True), dict(sendMode="auto"), dict(freshSession=True),
                       dict(schedule={"type": "webhook"}), dict(boundThreadId="ops", caller="ops")):
            self.bind(ok=False, **change)
        self.bind(caller="wrong", ok=False)
        self.state["work"] = [outcome("A")]
        self.commit()
        self.bind(ok=False)

    def test_operations_cannot_rotate_a_bound_program(self):
        self.bind()
        self.bind(ok=False)
        self.cli("move", "--chief", "t3-thread://v2/env/other", ok=False)
        self.assertEqual(json.loads(self.program.source.read_text())["chief"], self.state["chief"])

    def test_owner_report_images_and_visual_files_reach_a_single_review_batch(self):
        self.bind()
        self.state["work"] = [outcome("A"), outcome("B", "planned"), outcome("C", "planned")]
        path = content_name(b"proof", ".png")
        image = self.program.folder / path
        image.parent.mkdir()
        image.write_bytes(b"proof")
        self.program.git("add", path)
        self.state["work"][0]["results"] = [dict(label="A", image=path, url="https://example.com/preview")]
        self.commit()
        self.assertNotIn("update", self.turn_end())
        self.assertIsNone(self.action("claim"))
        media = self.container / "visuals/work/B"
        media.mkdir(parents=True)
        (media / "proof.mp4").touch()
        self.state["work"][1] = outcome("B")
        self.commit()
        self.assertEqual(self.turn_end()["update"], "claim")
        self.assertEqual(self.action("claim")["task"], "schedule")
        self.assertIsNone(self.action("claim"))
        batch = self.read()
        self.assertEqual(batch["events"], [dict(kind="review", work=["A", "B"])])
        self.confirm(batch)
        self.assertNotIn("update", self.turn_end())
        self.state["work"][1] = outcome("B", "planned")
        self.commit()
        self.assertEqual(self.turn_end()["update"], "claim")
        self.assertEqual(self.action("claim")["events"], [dict(kind="regression", id="B")])

    def test_retry_and_confirmation_preserve_later_events(self):
        self.bind()
        self.state["work"] = [outcome("A", "planned")]
        self.commit()
        for _ in range(2):
            self.action("flag", "--kind", "risk", "--work", "A", "--key", "vendor-delay")
        self.assertIsNone(self.action("claim"))
        self.turn_end()
        claim = self.action("claim")
        self.assertEqual(len(claim["events"]), 1)
        self.action("retry", "--token", claim["token"])
        self.assertEqual(self.action("claim")["events"], claim["events"])
        self.action("read", ok=False)
        batch = self.read()
        self.action("confirm", "--token", batch["token"], caller="pin", ok=False)
        self.action("flag", "--kind", "milestone", "--work", "A", "--key", "beta")
        self.turn_end()
        self.assertEqual(self.action("status")["batch"], batch["events"])
        self.assertEqual(self.confirm(batch), "claim")
        self.assertEqual([e["kind"] for e in self.action("claim")["events"]], ["milestone"])

    def test_bound_user_wait_keeps_hourly_heartbeat_after_delivery(self):
        self.bind()
        self.state["decisions"] = [question()]
        self.commit()
        self.assertIn("Check missed decisions before slowing to hourly", self.cli("status"))

    def test_stale_decision_is_filtered_and_chief_change_fails_closed(self):
        self.bind()
        self.state["decisions"] = [question()]
        self.commit()
        self.turn_end()
        self.assertEqual(self.action("claim")["events"][0]["id"], "D1")
        self.state["decisions"] = []
        self.commit()
        self.assertEqual(self.read()["events"], [])
        self.state["chief"] = "t3-thread://v2/env/replacement"
        self.commit()
        self.action("read", caller="pin", ok=False)

    def test_decision_draft_survives_interruption_and_retries(self):
        self.bind()
        self.state["decisions"] = [question()]
        self.commit()
        self.turn_end()
        first = self.action("claim")
        self.read()
        self.assertEqual(self.action("status")["due"], "check-delivery")
        self.action("retry", "--token", first["token"])
        self.assertEqual(self.action("claim")["events"], first["events"])

    def test_completion_only_after_a_clean_passing_turn_end(self):
        self.bind()
        self.state["work"] = [outcome("A")]
        self.commit()
        self.program.write(self.state | {"next": "dirty"})
        self.assertTrue(self.turn_end(False)["uncommitted"])
        self.assertIsNone(self.action("claim"))
        self.program.write(self.state)
        self.assertEqual(self.turn_end()["update"], "claim")
        self.assertEqual(self.action("claim")["events"], [dict(kind="complete")])

    def test_late_followup_withholds_completion_until_a_new_passing_turn(self):
        self.bind()
        self.state["work"] = [outcome("A")]
        self.commit()
        self.turn_end()
        self.action("claim")
        discovery = dict(id="F1", date=AT, origin="review", work="A", text="Retry failure", route="pending", status="open")
        self.state["discoveries"] = [discovery]
        self.commit()
        self.assertEqual(self.turn_end(False)["verdict"], "runnable")
        self.assertEqual(self.read()["events"], [])
        discovery.update(route="Issue #42", status="routed")
        self.commit()
        self.assertIsNone(self.action("claim"))
        self.assertEqual(self.turn_end()["update"], "claim")
        self.action("claim")
        batch = self.read()
        self.assertEqual(batch["events"], [dict(kind="complete")])
        self.confirm(batch)
        self.assertFalse(self.action("status")["events"])

    def test_changed_record_keeps_other_updates_while_completion_waits(self):
        self.bind()
        self.state["work"] = [outcome("A")]
        self.commit()
        self.action("flag", "--kind", "milestone", "--work", "A", "--key", "beta")
        self.turn_end()
        self.action("claim")
        self.state["decisions"] = [question()]
        self.commit()
        batch = self.read()
        self.assertEqual([e["kind"] for e in batch["events"]], ["milestone"])
        self.confirm(batch)
        self.assertEqual(self.turn_end()["update"], "claim")
        self.assertEqual([e["kind"] for e in self.action("claim")["events"]], ["decision"])

    def test_final_update_can_retry_until_operations_confirms_visible_reply(self):
        self.bind()
        self.state.update(work=[outcome("A")], grant=dict(date=AT, heartbeat="task"))
        self.commit()
        result = self.turn_end()
        self.assertEqual(result["update"], "claim")
        self.assertTrue(result["heartbeatActive"])

        def tick():
            return json.loads(self.cli("status", "--heartbeat", "--json"))["heartbeat"]

        for _ in range(2):
            self.assertEqual(tick(), "wake")
        for interruption in ("queued", "drafted", None):
            token = self.action("claim")["token"]
            self.assertNotEqual(tick(), "done")
            self.action("confirm", "--token", token, ok=False)
            if interruption != "queued":
                self.read()
                self.assertEqual(self.action("status")["due"], "check-delivery")
            if interruption:
                self.action("retry", "--token", token)
        self.action("confirm", "--token", token)
        self.assertEqual(tick(), "done")
        self.turn_end(False)
        self.state["grant"]["heartbeat"] = "None (program done)"
        self.commit()
        self.turn_end()

    def test_continuation_invalidates_earlier_final_draft(self):
        self.bind()
        self.state["work"] = [outcome("A")]
        self.commit()
        self.turn_end()
        token = self.action("claim")["token"]
        self.read()
        self.state["work"].append(outcome("B", "planned"))
        self.commit()
        self.turn_end()
        self.state["work"][1] = outcome("B")
        self.commit()
        self.assertEqual(self.turn_end()["update"], "claim")
        self.action("confirm", "--token", token, ok=False)

    def test_phone_answer_prompts_once_for_confirmation_on_current_decision(self):
        self.bind()
        self.state["decisions"] = [question()]
        self.commit()
        self.turn_end()
        self.action("claim")
        self.confirm(self.read())
        key = digest(["decisions", question() | {"media": []}])
        identity = digest(["example", key, "answer", "Yes"])
        receipt = dict(id=identity, key=key, action="answer", item="D1", text="Yes")
        receipts = self.container / "inbox-receipts"
        receipts.mkdir()
        (receipts / f"{identity}.json").write_text(json.dumps(receipt))
        for _ in range(2):
            self.action("request", "--key", identity)
        self.assertEqual(self.turn_end()["update"], "claim")
        self.assertEqual([e["kind"] for e in self.action("claim")["events"]], ["confirmation"])
        self.state["decisions"] = []
        self.commit()
        self.assertEqual(self.read()["events"], [])

    def test_filing_decision_reaches_inbox_before_routing_or_sending_a_held_reply(self):
        self.bind()
        self.state["work"] = [outcome("A")]
        self.state["decisions"] = [question() | dict(holdsDiscoveries=["A-F1", "A-F2"])]
        self.state["discoveries"] = [
            dict(id="A-F1", date=AT, origin="review", text="Retry failure", work="A", status="open",
                 route="pending", thread="PRRT_1", reply="pending"),
            dict(id="A-F2", date=AT, origin="report", text="Missing docs", work="A", status="open",
                 route="pending"),
        ]
        for invalid in ("A-F1", ["unknown"]):
            self.program.write(self.state | {"decisions": [question() | dict(holdsDiscoveries=invalid)]})
            self.cli("validate", ok=False)
        self.commit()

        def routes():
            items = json.loads(self.cli("assess"))["runnable"]
            return [(item["kind"], item["id"]) for item in items if item["id"].startswith("A-F")]

        self.cli("discovery", "--id", "A-F3", "--add", "--origin", "report", "--text", "Unrelated")
        self.assertEqual(routes(), [("route discovery", "A-F3")])
        self.cli("discovery", "--id", "A-F3", "--route", "Other issue")
        self.assertEqual(self.turn_end()["verdict"], "waiting")
        self.assertEqual(self.action("claim")["events"][0]["id"], "D1")
        self.cli("discovery", "--id", "A-F1", "--route", "Premature", ok=False)
        self.cli("answer", "--decision", "D1", "--text", "File", "--source", "User")
        self.assertEqual(routes(), [("route discovery", "A-F1"), ("route discovery", "A-F2")])
        for identity in ("A-F1", "A-F2"):
            self.cli("discovery", "--id", identity, "--route", "Issue #42")
        self.assertEqual(routes(), [("send deferred reply", "A-F1")])
        self.cli("reopen", "--decision", "D1", "--why", "Confirm reply permission")
        self.assertEqual(routes(), [])
        self.cli("discovery", "--id", "A-F1", "--reply-sent", ok=False)
        self.cli("answer", "--decision", "D1", "--text", "Reply", "--source", "User")
        self.assertEqual(routes(), [("send deferred reply", "A-F1")])
        self.cli("discovery", "--id", "A-F1", "--reply-sent")
        self.assertEqual(routes(), [])
