import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import updates
from record import Record, build_init_state
from test_record import outcome
from test_render_dashboard import Program


class Updates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name) / "record"
        folder.mkdir()
        self.program = Program(folder)
        self.record = Record(self.program.source)
        self.state = build_init_state("App", "Launch", "t3-thread://v2/env/ops", "Build")
        self.commit()
        self.task = dict(boundThreadId="pin", scheduledTaskId="schedule", enabled=False,
                         sendMode="queue", freshSession=False, schedule={"type": "interval"})
        self.env = patch.dict(os.environ, T3CODE_THREAD_ID="pin")
        self.env.start()
        self.addCleanup(self.env.stop)

    def commit(self):
        self.program.write(self.state, "2026-12-08T01:30:00Z")

    def bind(self):
        updates.bind(self.record, self.task)
        os.environ["T3CODE_THREAD_ID"] = "ops"

    def test_only_fresh_distinct_ensemble_with_a_paused_bound_task(self):
        for change in (dict(boundThreadId="ops"), dict(enabled=True), dict(sendMode="auto"),
                       dict(freshSession=True), dict(schedule={"type": "webhook"})):
            with self.assertRaises(ValueError):
                updates.bind(self.record, self.task | change)
        os.environ["T3CODE_THREAD_ID"] = "ops"
        with self.assertRaises(ValueError):
            updates.bind(self.record, self.task | dict(boundThreadId="ops"))
        self.state["work"] = [outcome("A", "building")]
        self.commit()
        os.environ["T3CODE_THREAD_ID"] = "pin"
        with self.assertRaises(ValueError):
            self.bind()
        self.assertIsNone(updates.scan(self.record, self.state, False))

    def test_owner_report_images_reach_review_and_trigger_a_batch(self):
        import inbox
        import inbox_sync
        from record import shown_pictures

        self.bind()
        target = inbox.Destination("box.demo.ts.net")
        self.state["hosting"] = target.url
        folder = self.record.file.parent
        (folder / "files").mkdir()
        files = {}
        for name in ("A", "B"):
            source = folder.parent / (name + ".png")
            source.write_bytes(name.encode())
            report = {"shown": [{"label": name, "image": str(source)}]}
            shown_pictures(report, files)
            self.state["work"].append(outcome(name, "landed") | {"results": report["shown"]})
        for name, content in files.items():
            (folder / name).write_bytes(content)
        self.commit()
        data, uploads = inbox_sync.snapshot(folder, target)
        self.assertEqual([row["media"] for row in data["work"]],
                         [[dict(file=Path(path).name, caption=name)] for name, path in zip(("A", "B"), files)])
        self.assertEqual(set(uploads.values()), {folder / name for name in files})
        self.assertEqual(updates.scan(self.record, self.state, False), "claim")

    def test_only_visual_batches_and_regressions_wake_once(self):
        self.bind()
        self.state["work"] = [outcome("A", "landed"), outcome("B", "in-review")]
        for name in ("A", "B"):
            media = self.record.file.parent.parent / "visuals/work" / name
            media.mkdir(parents=True)
            (media / "proof.mp4").touch()
        self.commit()
        self.assertIsNone(updates.scan(self.record, self.state, False))
        self.state["work"][1] = outcome("B", "landed")
        self.commit()
        self.assertEqual(updates.scan(self.record, self.state, False), "claim")
        claim = updates.action(self.record, "claim")
        self.assertEqual(claim["task"], "schedule")
        self.assertIsNone(updates.action(self.record, "claim"))
        os.environ["T3CODE_THREAD_ID"] = "pin"
        batch = updates.action(self.record, "read")
        self.assertEqual(batch["events"], [{"kind": "review", "work": ["A", "B"]}])
        os.environ["T3CODE_THREAD_ID"] = "ops"
        updates.action(self.record, "confirm", token=batch["token"])
        self.assertIsNone(updates.scan(self.record, self.state, False))
        self.state["work"][1] = outcome("B", "building")
        self.commit()
        self.assertEqual(updates.scan(self.record, self.state, False), "claim")

    def test_retry_reuses_pending_work_and_confirmation_never_drops_a_later_change(self):
        self.bind()
        self.state["work"] = [outcome("A", "building")]
        self.commit()
        for _ in range(2):
            updates.action(self.record, "flag", kind="risk", work="A", key="vendor-delay")
        self.assertIsNone(updates.action(self.record, "claim"))
        updates.scan(self.record, self.state, False)
        claim = updates.action(self.record, "claim")
        self.assertEqual(len(claim["events"]), 1)
        with patch("updates.time.time", return_value=10**11):
            self.assertEqual(updates.action(self.record, "status")["due"], "check-delivery")
            self.assertIsNone(updates.action(self.record, "claim"))
        updates.action(self.record, "retry", token=claim["token"])
        retried = updates.action(self.record, "claim")
        self.assertEqual(claim["events"], retried["events"])
        with self.assertRaises(ValueError):
            updates.action(self.record, "read")
        os.environ["T3CODE_THREAD_ID"] = "pin"
        batch = updates.action(self.record, "read")
        with self.assertRaises(ValueError):
            updates.action(self.record, "confirm", token=batch["token"])
        os.environ["T3CODE_THREAD_ID"] = "ops"
        updates.action(self.record, "flag", kind="milestone", work="A", key="beta")
        updates.scan(self.record, self.state, False)
        self.assertEqual(updates.action(self.record, "status")["batch"], batch["events"])
        self.assertEqual(updates.action(self.record, "confirm", token=batch["token"]), "claim")
        remaining = updates.action(self.record, "claim")
        self.assertEqual([e["kind"] for e in remaining["events"]], ["milestone"])

    def test_stale_decision_is_filtered_and_chief_change_fails_closed(self):
        self.bind()
        self.state["work"] = [outcome("A", "building")]
        self.state["decisions"] = [{"id": "D1", "status": "open", "question": "Hold?"}]
        self.commit()
        updates.scan(self.record, self.state, False)
        self.assertEqual(updates.action(self.record, "claim")["events"][0]["kind"], "decision")
        self.state["decisions"][0]["status"] = "answered"
        self.commit()
        os.environ["T3CODE_THREAD_ID"] = "pin"
        self.assertEqual(updates.action(self.record, "read")["events"], [])
        self.state["chief"] = "t3-thread://v2/env/replacement"
        self.commit()
        with self.assertRaises(ValueError):
            updates.action(self.record, "read")

    def test_filing_decision_reaches_inbox_before_routing_or_sending_a_held_reply(self):
        from record import Refused, arguments, check_status, record_discovery, reopen_decision, report, settle
        from render_dashboard import assess, validate
        self.bind()
        at = "2026-12-08T01:30:00Z"
        self.state["work"] = [outcome("A", "landed")]
        self.state["decisions"] = [dict(id="A-D1", question="File externally?", date=at,
                                        source="Closing report", status="open", blocks=[],
                                        holdsDiscoveries=["A-F1", "A-F2"])]
        self.state["discoveries"] = [
            dict(id="A-F1", date=at, origin="review", text="Retry failure", work="A", status="open",
                 route="pending", thread="PRRT_1", reply="pending"),
            dict(id="A-F2", date=at, origin="report", text="Missing docs", work="A", status="open",
                 route="pending"),
        ]
        decision = self.state["decisions"][0]
        for invalid in ("A-F1", ["unknown"]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "holdsDiscoveries"):
                validate(dict(self.state, decisions=[dict(decision, holdsDiscoveries=invalid)]))
        record_discovery(self.state, at, identity="A-F3", add=True, origin="report", text="Unrelated")
        self.assertEqual([item["id"] for item in assess(validate(self.state), at, {})["runnable"]], ["A-F3"])
        record_discovery(self.state, at, identity="A-F3", route="Other issue")
        self.commit()
        args = arguments().parse_args(["status", "--state", str(self.record.file), "--turn-end"])
        with patch("builtins.print"), patch.object(self.record, "render", return_value="current"):
            self.assertEqual(check_status(args, self.record, None, None)["verdict"], "waiting")
        self.assertEqual(updates.action(self.record, "claim")["events"][0]["id"], "A-D1")
        with self.assertRaisesRegex(Refused, "A-D1"):
            record_discovery(self.state, at, identity="A-F1", route="Premature")
        settle(self.state, at, "A-D1", "File", "answered", source="User")

        def routes():
            return [(item["kind"], item["id"]) for item in assess(validate(self.state), at, {})["runnable"]
                    if item["id"].startswith("A-F")]

        self.assertEqual(routes(), [("route discovery", "A-F1"), ("route discovery", "A-F2")])
        for identity in ("A-F1", "A-F2"):
            record_discovery(self.state, at, identity=identity, route="Issue #42")
        self.assertEqual(routes(), [("send deferred reply", "A-F1")])
        reopen_decision(self.state, at, "A-D1", "Confirm reply permission")
        block = dict(outcome="A", state="ready", followups=[
            dict(id="A-F1", text="Retry failure", evidence="New log", thread="PRRT_1"),
        ])
        _, notes = report(self.state, at, "A", block, "review", {})
        self.assertNotIn("--reply-sent", " ".join(notes))
        self.assertEqual(routes(), [])
        with self.assertRaisesRegex(Refused, "A-D1"):
            record_discovery(self.state, at, identity="A-F1", reply_sent=True)
        settle(self.state, at, "A-D1", "Reply", "answered", source="User")
        self.assertEqual(routes(), [("send deferred reply", "A-F1")])
        record_discovery(self.state, at, identity="A-F1", reply_sent=True)
        self.assertEqual(routes(), [])

    def test_completion_only_after_a_clean_passing_turn_end(self):
        from record import arguments, check_status
        self.bind()
        self.state.update(work=[outcome("A", "landed")], grant={"date": "2026-12-08T01:30:00Z", "heartbeat": "None (program done)"})
        self.commit()
        args = arguments().parse_args(["status", "--state", str(self.record.file), "--turn-end"])
        with patch("builtins.print"), patch.object(self.record, "render", return_value="current"):
            self.program.write(self.state | {"next": "dirty"})
            self.assertFalse(check_status(args, self.record, None, lambda _: {"status": "idle"})["passes"])
            self.assertIsNone(updates.action(self.record, "claim"))
            self.program.write(self.state)
            self.assertEqual(check_status(args, self.record, None, lambda _: {"status": "idle"})["update"], "claim")
        self.assertEqual(updates.action(self.record, "claim")["events"], [{"kind": "complete"}])

    def test_late_followup_withholds_completion_until_a_new_passing_turn(self):
        from record import arguments, check_status, record_discovery
        self.bind()
        at = "2026-12-08T01:30:00Z"
        self.state.update(work=[outcome("A", "landed")], grant={"date": at, "heartbeat": "task"})
        self.commit()
        args = arguments().parse_args(["status", "--state", str(self.record.file), "--turn-end"])

        def turn_end():
            with patch("builtins.print"), patch.object(self.record, "render", return_value="current"):
                return check_status(args, self.record, None, None)

        self.assertEqual(turn_end()["update"], "claim")
        updates.action(self.record, "claim")
        record_discovery(self.state, at, identity="A-F1", add=True, origin="review", work="A", text="Retry failure")
        self.commit()
        self.assertFalse(turn_end()["passes"])
        with patch.dict(os.environ, T3CODE_THREAD_ID="pin"):
            self.assertEqual(updates.action(self.record, "read")["events"], [])

        record_discovery(self.state, at, identity="A-F1", route="Issue #42")
        self.commit()
        self.assertIsNone(updates.action(self.record, "claim"))
        self.assertEqual(turn_end()["update"], "claim")
        updates.action(self.record, "claim")
        with patch.dict(os.environ, T3CODE_THREAD_ID="pin"):
            batch = updates.action(self.record, "read")
        self.assertEqual(batch["events"], [{"kind": "complete"}])
        updates.action(self.record, "confirm", token=batch["token"])
        self.assertFalse(updates.action(self.record, "status")["events"])

    def test_changed_record_keeps_other_updates_while_completion_waits(self):
        self.bind()
        self.state["work"] = [outcome("A", "landed")]
        self.commit()
        updates.action(self.record, "flag", kind="milestone", work="A", key="beta")
        updates.scan(self.record, self.state, True)
        updates.action(self.record, "claim")
        self.state["decisions"] = [{"id": "D1", "status": "open", "question": "Ship?"}]
        self.commit()
        with patch.dict(os.environ, T3CODE_THREAD_ID="pin"):
            batch = updates.action(self.record, "read")
        self.assertEqual([item["kind"] for item in batch["events"]], ["milestone"])
        updates.action(self.record, "confirm", token=batch["token"])
        self.assertEqual(updates.scan(self.record, self.state, False), "claim")
        self.assertEqual([item["kind"] for item in updates.action(self.record, "claim")["events"]], ["decision"])

    def test_final_update_can_retry_until_operations_confirms_visible_reply(self):
        from record import arguments, check_status
        self.bind()
        self.state.update(work=[outcome("A", "landed")], grant={"date": "2026-12-08T01:30:00Z", "heartbeat": "task"})
        self.commit()
        args = arguments().parse_args(["status", "--state", str(self.record.file), "--turn-end"])
        with patch("builtins.print"), patch.object(self.record, "render", return_value="current"):
            result = check_status(args, self.record, None, lambda _: {"status": "idle"})
            self.assertEqual(result["update"], "claim")
            self.assertTrue(result["heartbeatActive"])
        def tick():
            with patch("builtins.print"):
                return check_status(arguments().parse_args(["status", "--state", str(self.record.file), "--heartbeat"]),
                                    self.record, None, lambda _: {"status": "idle"})
        for _ in range(2):
            self.assertEqual(tick()["heartbeat"], "wake")
        for interruption in ("queued", "drafted", None):
            claim = updates.action(self.record, "claim")
            token = claim["token"]
            self.assertNotEqual(tick()["heartbeat"], "done")
            self.assertEqual(claim["events"], [{"kind": "complete"}])
            with self.assertRaises(ValueError):
                updates.action(self.record, "confirm", token=token)
            if interruption != "queued":
                os.environ["T3CODE_THREAD_ID"] = "pin"
                updates.action(self.record, "read")
                os.environ["T3CODE_THREAD_ID"] = "ops"
                self.assertEqual(updates.action(self.record, "status")["due"], "check-delivery")
            if interruption:
                updates.action(self.record, "retry", token=token)
        updates.action(self.record, "confirm", token=token)
        self.assertIsNone(updates.scan(self.record, self.state, True))
        self.assertFalse(updates.action(self.record, "status")["events"])
        self.assertEqual(tick()["heartbeat"], "done")
        with patch("builtins.print"), patch.object(self.record, "render", return_value="current"):
            self.assertFalse(check_status(args, self.record, None, lambda _: {"status": "idle"})["passes"])
            self.state["grant"]["heartbeat"] = "None (program done)"
            self.commit()
            self.assertTrue(check_status(args, self.record, None, lambda _: {"status": "idle"})["passes"])

    def test_continuation_invalidates_earlier_final_draft(self):
        self.bind()
        self.state["work"] = [outcome("A", "landed")]
        self.commit()
        updates.scan(self.record, self.state, True)
        token = updates.action(self.record, "claim")["token"]
        os.environ["T3CODE_THREAD_ID"] = "pin"
        updates.action(self.record, "read")
        os.environ["T3CODE_THREAD_ID"] = "ops"
        self.state["work"].append(outcome("B", "building"))
        self.commit()
        updates.scan(self.record, self.state, False)
        self.state["work"][1] = outcome("B", "landed")
        self.commit()
        self.assertEqual(updates.scan(self.record, self.state, True), "claim")
        with self.assertRaises(ValueError):
            updates.action(self.record, "confirm", token=token)

    def test_decision_draft_survives_interruption_and_retries(self):
        self.bind()
        self.state["decisions"] = [{"id": "D1", "status": "open", "question": "Hold?"}]
        self.commit()
        updates.scan(self.record, self.state, False)
        claim = updates.action(self.record, "claim")
        os.environ["T3CODE_THREAD_ID"] = "pin"
        updates.action(self.record, "read")
        os.environ["T3CODE_THREAD_ID"] = "ops"
        self.assertEqual(updates.reminder(self.record, self.state), "check-delivery")
        updates.action(self.record, "retry", token=claim["token"])
        self.assertEqual(updates.action(self.record, "claim")["events"], claim["events"])

    def test_phone_answer_prompts_once_for_confirmation_on_current_decision(self):
        import inbox_sync
        self.bind()
        self.state["decisions"] = [{"id": "D1", "status": "open", "question": "Ship?"}]
        self.commit()
        updates.scan(self.record, self.state, False)
        first = updates.action(self.record, "claim")
        os.environ["T3CODE_THREAD_ID"] = "pin"
        updates.action(self.record, "read")
        os.environ["T3CODE_THREAD_ID"] = "ops"
        updates.action(self.record, "confirm", token=first["token"])
        with patch.object(inbox_sync, "verify", return_value={"chief": self.state["chief"], "submission": {"action": "answer", "item": "D1"}}):
            for _ in range(2):
                updates.action(self.record, "request", key="a" * 64)
        self.assertEqual(updates.scan(self.record, self.state, False), "claim")
        claim = updates.action(self.record, "claim")
        self.assertEqual([e["kind"] for e in claim["events"]], ["confirmation"])
        self.state["decisions"][0]["status"] = "answered"
        self.commit()
        os.environ["T3CODE_THREAD_ID"] = "pin"
        self.assertEqual(updates.action(self.record, "read")["events"], [])

    def test_operations_cannot_rotate_a_bound_program(self):
        import record
        self.bind()
        with patch("builtins.print") as output:
            result = record.main(["move", "--state", str(self.record.file), "--chief", "t3-thread://v2/env/other"])
        self.assertEqual(result, 1)
        self.assertIn("ensemble", str(output.call_args))
        self.assertEqual(record.committed(self.record.file)["chief"], self.state["chief"])
