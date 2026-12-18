#!/usr/bin/env python3
"""Submit a verified PR or stack to GitHub's merge API, pinned to the top PR's verified head.

GitHub refuses the request if the top head moved or a lower layer has commits the top
head lacks. Every PR's head is re-read just before submitting, so lower layers that
moved since the gate are refused here.
"""

import argparse
import json
import re
import subprocess
import sys
import time

EXIT_CODES = {"merged": 0, "enqueued": 0, "blocked": 2, "pending": 3}
FULL_SHA = re.compile(r"[0-9a-f]{40}")
PR_URL = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)")
METHODS = {"merge": "mergeCommitAllowed", "squash": "squashMergeAllowed",
           "rebase": "rebaseMergeAllowed"}
READ_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    mergeCommitAllowed squashMergeAllowed rebaseMergeAllowed
    pullRequest(number: $number) {
      number state isDraft headRefOid isMergeQueueEnabled
      stackEntry { position stack { number entries(first: 100) {
        nodes { position pullRequest { number state } } } } }
    }
  }
}
"""


class Blocked(Exception):
    """Nothing was submitted, or GitHub refused the submission."""


class ReadError(Exception):
    pass


def run_gh(args, stdin=None):
    try:
        result = subprocess.run(["gh", *args], text=True, capture_output=True, input=stdin)
    except OSError as error:
        raise ReadError(f"could not run gh: {error}") from error
    return result.returncode, result.stdout, result.stderr.strip()


def target(value):
    pr, separator, head = value.rpartition("=")
    if not separator or not FULL_SHA.fullmatch(head):
        raise argparse.ArgumentTypeError(f"{value!r}: give PR=HEAD with the full 40-character SHA")
    return pr, head


def read(gh, pr):
    code, out, err = gh(["pr", "view", pr, "--json", "url"])
    if code != 0:
        raise ReadError(err or f"could not resolve {pr}")
    owner, name, number = PR_URL.search(json.loads(out)["url"]).groups()
    code, out, err = gh(["api", "graphql", "-f", f"query={READ_QUERY}", "-f", f"owner={owner}",
                         "-f", f"name={name}", "-F", f"number={number}"])
    if code != 0:
        raise ReadError(err or f"could not read {pr}")
    repository = json.loads(out)["data"]["repository"]
    return f"{owner}/{name}", repository.pop("pullRequest"), repository


def plan(reads, heads, method):
    """Check the set against GitHub's current state; return (top PR, request body)."""
    repos = {repo for repo, _, _ in reads}
    if len(repos) != 1:
        raise Blocked("every PR must be in one repository")
    for _, pr, _ in reads:
        if pr["state"] == "CLOSED" or (pr["state"] == "OPEN" and pr["isDraft"]):
            raise Blocked(f"#{pr['number']} is {'a draft' if pr['isDraft'] else 'closed'}")
        if pr["headRefOid"] != heads[pr["number"]]:
            raise Blocked(f"#{pr['number']} head is {pr['headRefOid']}, not the verified "
                          f"{heads[pr['number']]}")
    prs = [pr for _, pr, _ in reads if pr["state"] == "OPEN"]
    if not prs:
        return None, None
    if all(pr["stackEntry"] for pr in prs):
        if len({pr["stackEntry"]["stack"]["number"] for pr in prs}) != 1:
            raise Blocked("these PRs are in different stacks")
        top = max(prs, key=lambda pr: pr["stackEntry"]["position"])
        layers = top["stackEntry"]["stack"]["entries"]["nodes"]
        missing = sorted(layer["pullRequest"]["number"] for layer in layers
                         if layer["position"] <= top["stackEntry"]["position"]
                         and layer["pullRequest"]["state"] != "MERGED"
                         and layer["pullRequest"]["number"] not in heads)
        if missing:
            raise Blocked(f"merging #{top['number']} also lands "
                          f"{', '.join(f'#{n}' for n in missing)}; name each with its verified head")
        bottom = min(prs, key=lambda pr: pr["stackEntry"]["position"])
    elif len(prs) == 1 and not prs[0]["stackEntry"]:
        top = bottom = prs[0]
    else:
        raise Blocked("name one unstacked PR, or the layers of one stack")
    body = {"sha": heads[top["number"]]}
    if bottom["isMergeQueueEnabled"]:
        return top, {**body, "merge_action": "merge_queue"}
    allowed = [name for name, field in METHODS.items() if reads[0][2][field]]
    if method is None and len(allowed) == 1:
        method = allowed[0]
    if method not in allowed:
        raise Blocked(f"pass --method; this repository allows {', '.join(allowed)}")
    return top, {**body, "merge_action": "direct_merge", "merge_method": method}


def submit(gh, repo, number, body, timeout, interval, sleep, clock):
    """PUT the request and poll it; return the final result, or the pending one at timeout."""
    path = f"repos/{repo}/pulls/{number}/merge-async"
    code, out, err = gh(["api", "--method", "PUT", path, "--input", "-"], json.dumps(body))
    result = parse(out)
    if result is None:
        if "404" in err:
            raise Blocked("the repository has no merge API (HTTP 404); nothing was submitted")
        raise Blocked(f"GitHub refused the request: {err or out.strip()}")
    deadline = clock() + timeout
    while result["status"] == "pending":
        pinned = result["details"].get("expected_head_sha")
        if pinned != body["sha"]:
            raise Blocked(f"an earlier merge request is pending for head {pinned}, not {body['sha']}")
        if clock() >= deadline:
            return result
        sleep(interval)
        code, out, err = gh(["api", f"{path}/{result['details']['uuid']}"])
        polled = parse(out)
        if polled is None:
            raise ReadError(f"could not read merge request {result['details']['uuid']}: {err}; "
                            "read the PRs on GitHub before you retry")
        result = polled
    return result


def parse(out):
    try:
        result = json.loads(out)
    except ValueError:
        return None
    return result if isinstance(result, dict) and "status" in result else None


def main(argv=None, gh=run_gh, sleep=time.sleep, clock=time.monotonic):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("targets", nargs="+", type=target, metavar="PR=HEAD",
                        help="PR number or URL and its verified head; name every unmerged layer "
                             "up to the top one you land")
    parser.add_argument("--method", choices=sorted(METHODS),
                        help="merge method without a merge queue (default: the only one allowed)")
    parser.add_argument("--timeout", type=float, default=600, help="seconds to poll the request")
    parser.add_argument("--interval", type=float, default=2, help="seconds between polls")
    args = parser.parse_args(argv)
    report = {"status": "blocked"}
    try:
        reads = [read(gh, pr) for pr, _ in args.targets]
        heads = {pr["number"]: head for (_, pr, _), (_, head) in zip(reads, args.targets)}
        top, body = plan(reads, heads, args.method)
        if top is None:
            print(json.dumps({"status": "merged", "message": "every PR already merged"}))
            return 0
        report.update(top=top["number"], action=body["merge_action"], sha=body["sha"])
        result = submit(gh, reads[0][0], top["number"], body, args.timeout, args.interval,
                        sleep, clock)
        message = result["details"].get("message", "")
        if result["status"] == "failed":
            raise Blocked(f"GitHub refused the merge: {message}")
        report.update(status=result["status"], message=message)
        if result["status"] == "pending":
            report["uuid"] = result["details"].get("uuid")
    except ReadError as error:
        print(f"land: {error}", file=sys.stderr)
        return 1
    except Blocked as blocked:
        report["message"] = str(blocked)
    print(json.dumps(report))
    return EXIT_CODES[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
