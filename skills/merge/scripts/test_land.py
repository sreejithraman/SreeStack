import contextlib
import io
import json
import unittest

import land

H1, H2, OTHER = "1" * 40, "2" * 40, "f" * 40


def stack(*prs, queue=False):
    """Give PRs (number, head) stack entries, bottom first."""
    nodes = [{"position": i, "pullRequest": {"number": n, "state": "OPEN"}}
             for i, (n, _) in enumerate(prs, start=1)]
    return {n: pr(n, head, position=i, nodes=nodes, queue=queue and i == 1)
            for i, (n, head) in enumerate(prs, start=1)}


def pr(number, head, position=None, nodes=None, queue=False, state="OPEN"):
    entry = {"position": position, "stack": {"number": 9, "entries": {"nodes": nodes}}} \
        if position else None
    return {"number": number, "state": state, "isDraft": False, "headRefOid": head,
            "isMergeQueueEnabled": queue, "stackEntry": entry}


class FakeGitHub:
    def __init__(self, prs, methods=("squash",), put=None, polls=()):
        self.prs, self.methods = prs, set(methods)
        self.put = put if put is not None else (0, {"status": "merged", "details": {}}, "")
        self.polls, self.sent = list(polls), []

    def __call__(self, args, stdin=None):
        if args[:2] == ["pr", "view"]:
            return 0, json.dumps({"url": f"https://github.com/o/r/pull/{args[2]}"}), ""
        if args[:2] == ["api", "graphql"]:
            number = int(args[-1].split("=")[1])
            repo = {field: name in self.methods for name, field in land.METHODS.items()}
            return 0, json.dumps({"data": {"repository": {**repo, "pullRequest": self.prs[number]}}}), ""
        if "--method" in args:
            self.sent.append((args[3], json.loads(stdin)))
            code, body, err = self.put
            return code, json.dumps(body) if isinstance(body, dict) else body, err
        self.sent.append(("poll", args[1]))
        code, body, err = self.polls.pop(0)
        return code, json.dumps(body) if isinstance(body, dict) else body, err


def run(fake, *args):
    out = io.StringIO()
    clock = iter(range(0, 100_000, 2))
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = land.main(list(args), gh=fake, sleep=lambda _: None, clock=lambda: next(clock))
    return code, json.loads(out.getvalue()) if out.getvalue() else None


def pending(sha, uuid="u1"):
    return {"status": "pending", "details": {"uuid": uuid, "expected_head_sha": sha}}


class LandTest(unittest.TestCase):
    def test_stack_without_queue_pins_the_top_head_and_polls_to_merged(self):
        fake = FakeGitHub(stack((1, H1), (2, H2)), put=(0, pending(H2), ""),
                          polls=[(0, pending(H2), ""), (0, {"status": "merged", "details": {}}, "")])
        code, report = run(fake, f"2={H2}", f"1={H1}")
        self.assertEqual((code, report["status"], report["top"]), (0, "merged", 2))
        self.assertEqual(fake.sent[0], ("repos/o/r/pulls/2/merge-async",
                                        {"sha": H2, "merge_action": "direct_merge",
                                         "merge_method": "squash"}))

    def test_queue_base_sends_merge_queue_without_a_method(self):
        fake = FakeGitHub(stack((1, H1), (2, H2), queue=True),
                          put=(0, {"status": "enqueued", "details": {}}, ""))
        code, report = run(fake, f"1={H1}", f"2={H2}")
        self.assertEqual((code, report["status"]), (0, "enqueued"))
        self.assertEqual(fake.sent[0][1], {"sha": H2, "merge_action": "merge_queue"})

    def test_single_unstacked_pr(self):
        fake = FakeGitHub({5: pr(5, H1, queue=True)}, put=(0, {"status": "enqueued", "details": {}}, ""))
        code, report = run(fake, f"5={H1}")
        self.assertEqual((code, report["top"], report["action"]), (0, 5, "merge_queue"))

    def test_moved_lower_head_blocks_before_submitting(self):
        fake = FakeGitHub(stack((1, OTHER), (2, H2)))
        code, report = run(fake, f"1={H1}", f"2={H2}")
        self.assertEqual(code, 2)
        self.assertIn("#1 head is", report["message"])
        self.assertEqual(fake.sent, [])

    def test_unnamed_lower_layer_blocks(self):
        fake = FakeGitHub(stack((1, H1), (2, H2)))
        code, report = run(fake, f"2={H2}")
        self.assertEqual(code, 2)
        self.assertIn("also lands #1", report["message"])
        self.assertEqual(fake.sent, [])

    def test_unstacked_prs_together_block(self):
        fake = FakeGitHub({5: pr(5, H1), 6: pr(6, H2)})
        code, report = run(fake, f"5={H1}", f"6={H2}")
        self.assertEqual(code, 2)
        self.assertEqual(fake.sent, [])

    def test_several_methods_need_one_named(self):
        fake = FakeGitHub({5: pr(5, H1)}, methods=("squash", "merge"))
        code, report = run(fake, f"5={H1}")
        self.assertEqual(code, 2)
        self.assertIn("pass --method", report["message"])
        code, _ = run(FakeGitHub({5: pr(5, H1)}, methods=("squash", "merge")),
                      "--method", "merge", f"5={H1}")
        self.assertEqual(code, 0)

    def test_github_refusal_blocks(self):
        failed = {"status": "failed", "details": {"message": "Stack needs to be rebased"}}
        fake = FakeGitHub(stack((1, H1), (2, H2)), put=(1, failed, "HTTP 400"))
        code, report = run(fake, f"1={H1}", f"2={H2}")
        self.assertEqual(code, 2)
        self.assertIn("Stack needs to be rebased", report["message"])

    def test_no_merge_api_blocks(self):
        not_found = {"message": "Not Found", "status": "404"}
        fake = FakeGitHub({5: pr(5, H1)}, put=(1, not_found, "gh: Not Found (HTTP 404)"))
        code, report = run(fake, f"5={H1}")
        self.assertEqual(code, 2)
        self.assertIn("no merge API", report["message"])

    def test_earlier_request_for_another_head_blocks(self):
        fake = FakeGitHub({5: pr(5, H1)}, put=(1, pending(OTHER), "HTTP 409"))
        code, report = run(fake, f"5={H1}")
        self.assertEqual(code, 2)
        self.assertIn("pending for head", report["message"])

    def test_failed_poll_is_a_read_error(self):
        fake = FakeGitHub({5: pr(5, H1)}, put=(0, pending(H1), ""), polls=[(1, "", "HTTP 404")])
        code, report = run(fake, f"5={H1}")
        self.assertEqual((code, report), (1, None))

    def test_timeout_reports_pending(self):
        fake = FakeGitHub({5: pr(5, H1)}, put=(0, pending(H1), ""),
                          polls=[(0, pending(H1), "")] * 3)
        code, report = run(fake, "--timeout", "4", f"5={H1}")
        self.assertEqual((code, report["status"], report["uuid"]), (3, "pending", "u1"))

    def test_rerun_after_partial_queue_merge_submits_the_rest(self):
        prs = stack((1, H1), (2, H2), queue=True)
        prs[1]["state"] = "MERGED"
        prs[1]["stackEntry"]["stack"]["entries"]["nodes"][0]["pullRequest"]["state"] = "MERGED"
        prs[2]["isMergeQueueEnabled"] = True
        fake = FakeGitHub(prs, put=(0, {"status": "enqueued", "details": {}}, ""))
        code, report = run(fake, f"1={H1}", f"2={H2}")
        self.assertEqual((code, report["status"], report["top"]), (0, "enqueued", 2))

    def test_rerun_after_everything_merged(self):
        fake = FakeGitHub({5: pr(5, H1, state="MERGED")})
        code, report = run(fake, f"5={H1}")
        self.assertEqual((code, report["status"], fake.sent), (0, "merged", []))

    def test_layer_merged_at_another_head_says_unverified_commits_landed(self):
        fake = FakeGitHub({5: pr(5, OTHER, state="MERGED")})
        code, report = run(fake, f"5={H1}")
        self.assertEqual(code, 2)
        self.assertIn("commits you didn't verify landed", report["message"])

    def test_validation_refusal_blocks(self):
        invalid = {"message": "Invalid request.", "status": "422"}
        fake = FakeGitHub({5: pr(5, H1)}, put=(1, invalid, "gh: Invalid request. (HTTP 422)"))
        code, report = run(fake, f"5={H1}")
        self.assertEqual(code, 2)
        self.assertIn("HTTP 422", report["message"])

    def test_lost_response_is_unknown_not_refused(self):
        for put in [(1, "", "connection reset by peer"),
                    (1, "<html>bad gateway</html>", "gh: HTTP 502")]:
            code, report = run(FakeGitHub({5: pr(5, H1)}, put=put), f"5={H1}")
            self.assertEqual((code, report), (1, None))

    def test_resume_polls_without_submitting(self):
        fake = FakeGitHub({5: pr(5, H1)}, polls=[(0, {"status": "enqueued", "details": {}}, "")])
        code, report = run(fake, "--resume", "u1", f"5={H1}")
        self.assertEqual((code, report["status"]), (0, "enqueued"))
        self.assertEqual(fake.sent, [("poll", "repos/o/r/pulls/5/merge-async/u1")])

    def test_conflicting_heads_for_one_pr_block(self):
        fake = FakeGitHub(stack((1, OTHER), (2, H2)))
        code, report = run(fake, f"1={H1}", f"1={OTHER}", f"2={H2}")
        self.assertEqual(code, 2)
        self.assertIn("two different heads", report["message"])
        self.assertEqual(fake.sent, [])

    def test_empty_resume_sends_nothing(self):
        fake = FakeGitHub({5: pr(5, H1)})
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            land.main(["--resume", "", f"5={H1}"], gh=fake)
        self.assertEqual(fake.sent, [])

    def test_invalid_interval_sends_nothing(self):
        fake = FakeGitHub({5: pr(5, H1)})
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            land.main(["--interval", "-1", f"5={H1}"], gh=fake)
        self.assertEqual(fake.sent, [])

    def test_heads_must_be_full_shas(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            land.main(["5=abc"], gh=FakeGitHub({}))


if __name__ == "__main__":
    unittest.main()
