import shutil
import unittest

from engine import shadow
from render_dashboard import assess, now
from test_render_dashboard import example


@unittest.skipUnless(shutil.which("blood"), "Blood compiler required")
class EngineTests(unittest.TestCase):
    def test_readiness_guards_match_on_identical_observations(self):
        state = example()
        row = state["work"][0]
        key = row["id"]
        state.update(work=[row], decisions=[], discoveries=[], landings=[], waits=[])
        row.update(finishLine="land", layers=[], owner={"name": "owner"}, blockedBy=[])

        def check(phase, threads=None):
            row["state"] = phase
            result = assess(state, now(), threads or {})
            comparison = shadow(state, threads or {}, result)
            self.assertTrue(comparison["matches"], (phase, comparison, result))

        check("building", {key: {"status": "running"}})
        state["waits"] = [dict(work=key, on="review", event="reply", date=now())]
        check("building")
        state["waits"] = []
        state["landings"] = [dict(id="L", work=[key], state="released")]
        check("ready")
        state["landings"] = []
        state["decisions"] = [dict(id="D", status="bounced", hold=True, blocks=[dict(id=key, phase="start")])]
        check("planned")
        check("ready")
        check("done")
        state["decisions"] = []
        state["work"].append(dict(row, id="other", state="building"))
        row["blockedBy"] = ["other"]
        check("planned")

    def test_work_and_verdict_match_existing_assessment(self):
        state = example()
        state.update(decisions=[], discoveries=[], waits=[], landings=[])
        row = state["work"][0]
        state["work"] = [row]
        row.update(blockedBy=[], finishLine="land", layers=[], owner={"name": "owner"})
        for phase, blocked in [("planned", ""), ("planned", "hold"), ("building", ""),
                               ("ready", ""), ("done", "")]:
            row.update(state=phase, blocked=blocked)
            result = assess(state, now(), {})
            self.assertTrue(shadow(state, {}, result)["matches"], phase)
        result["verdict"] = "runnable"
        self.assertFalse(shadow(state, {}, result)["matches"])

    def test_snapshot_tracks_cancellation_and_approval_counts_but_not_read_times(self):
        from engine import snapshot

        state = example()
        row = state["work"][0]
        key = row["id"]
        seen = row["owner"]["seen"] = dict(state="running", approvals=1, at=now())
        landing = dict(id="L1", work=[key], state="released")
        state["landings"] = [landing]
        result = assess(state, now(), {})
        before = snapshot(state, result)
        seen["at"] = "2026-11-01T00:00:00Z"
        self.assertEqual(snapshot(state, result), before)
        seen["approvals"] = 2
        self.assertEqual(shadow(state, {}, result, before)["changed"], [key])
        before = snapshot(state, result)
        landing["state"] = "cancelling"
        self.assertEqual(shadow(state, {}, result, before)["changed"], [key])

    def test_changes_include_new_and_removed_work_and_ignore_age(self):
        from engine import snapshot

        state = example()
        result = assess(state, now(), {})
        before = snapshot(state, result)
        self.assertEqual(shadow(state, {}, result, before)["changed"], [])
        key = state["work"][0]["id"]
        state["work"][0]["acceptance"] = "Smoke test failed"
        self.assertEqual(shadow(state, {}, result, before)["changed"], [key])
        before = snapshot(state, result)
        owner = state["work"][0]["owner"]
        owner["session"] = "replacement"
        self.assertEqual(shadow(state, {}, result, before)["changed"], [key])
        del before[key]
        before["removed"] = "old"
        self.assertEqual(set(shadow(state, {}, result, before)["changed"]), {key, "removed"})

    def test_holds_and_ambiguous_effects_never_recommend_retry(self):
        from engine import run_engine

        for kind, advice in (("approval", "await-approval"), ("credentials", "use-credentials"),
                             ("unknown-owner", "reconcile-owner")):
            for count in (1, 3):
                self.assertEqual(run_engine(dict(kind=kind, attempts=count), "failure"), advice)
