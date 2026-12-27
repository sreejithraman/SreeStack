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
        updates.action(self.record, "ack", token=batch["token"])
        os.environ["T3CODE_THREAD_ID"] = "ops"
        self.assertIsNone(updates.scan(self.record, self.state, False))
        self.state["work"][1] = outcome("B", "building")
        self.commit()
        self.assertEqual(updates.scan(self.record, self.state, False), "claim")

    def test_retry_reuses_pending_work_and_ack_never_drops_a_later_change(self):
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
            updates.action(self.record, "ack", token=claim["token"])
        os.environ["T3CODE_THREAD_ID"] = "ops"
        updates.action(self.record, "flag", kind="milestone", work="A", key="beta")
        updates.scan(self.record, self.state, False)
        os.environ["T3CODE_THREAD_ID"] = "pin"
        self.assertEqual(updates.action(self.record, "ack", token=batch["token"]), "read")
        remaining = updates.action(self.record, "read")
        self.assertEqual([e["kind"] for e in remaining["events"]], ["milestone"])
        updates.action(self.record, "ack", token=remaining["token"])
        self.assertIsNone(updates.action(self.record, "read"))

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

    def test_operations_cannot_rotate_a_bound_program(self):
        import record
        self.bind()
        with patch("builtins.print") as output:
            result = record.main(["move", "--state", str(self.record.file), "--chief", "t3-thread://v2/env/other"])
        self.assertEqual(result, 1)
        self.assertIn("ensemble", str(output.call_args))
        self.assertEqual(record.committed(self.record.file)["chief"], self.state["chief"])
