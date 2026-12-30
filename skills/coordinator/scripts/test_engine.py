import shutil
import unittest

from engine import shadow
from render_dashboard import assess, now
from test_render_dashboard import example


@unittest.skipUnless(shutil.which("blood"), "Blood compiler required")
class EngineTests(unittest.TestCase):
    def test_work_and_verdict_match_existing_assessment(self):
        state = example()
        state.update(decisions=[], discoveries=[], waits=[])
        row = state["work"][0]
        state["work"] = [row]
        row.update(needs=[], finishLine="land", layers=[], owner={"name": "owner"})
        for phase, blocked in [("planned", ""), ("planned", "hold"), ("building", ""),
                               ("ready", ""), ("done", "")]:
            row.update(state=phase, blocked=blocked)
            result = assess(state, now(), {})
            self.assertTrue(shadow(state, {}, result)["matches"], phase)
        result["verdict"] = "runnable"
        self.assertFalse(shadow(state, {}, result)["matches"])
