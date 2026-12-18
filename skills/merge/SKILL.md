---
name: merge
description: Use when the user asks to merge a PR or stack, or to keep a finished change, and finish its issues and cleanup.
---

# Merge

Land a finished change. Start from a PR, a stack, or a local change the user kept.
Leave it merged and shown, with issues settled and task resources cleaned up. You are done when
GitHub reports every PR in the set merged, and each issue and cleanup target has a result.

A workflow's **Land** finish line, picked under its policy, is a merge request too. A merge
request authorizes landing the scoped work, closing fully resolved issues, and cleaning up
task-owned temporary resources. It also covers fixes that
[continue](../review-sweep/references/classification.md#continue-or-stop). Honor the user's
limits.

## Shared rules

- **Sole readiness gate:** [`pr_state`](../pr/references/watch.md#read-the-state) is the only
  valid readiness and merge gate; host PR tools (`pull_request_read`, `pull_request_merge`, or a
  GitHub connector) do not run or replace it because they do not check `review-fix-loop`,
  `## Provisional`, or complete paginated readiness.
- **Caller-owned repair mode:** if the caller keeps its own repair owner, handle any stop below
  first, then repair nothing—return every failure, comment, missing review or verification gap,
  and stop to the caller so it can resume that owner.

## Steps

1. **Scope.** Identify the repository, PRs, landing branch, and evidence. Ask for the target if a
   merge request could refer to several PRs. If the work has no PR, publish it through
   [PR](../pr/SKILL.md#publish), then continue here. For stacks, use
   [gh-stack](../gh-stack/SKILL.md) to resolve the exact merge set and command target.
   Authorization must cover every layer. An already merged PR skips to step 4. Read whether the
   landing branch has a merge queue from the PR, or a stack's bottom PR, and read it again if
   that base changes:
   `gh api graphql -f query='query{repository(owner:"<owner>",name:"<repo>"){pullRequest(number:<PR>){isMergeQueueEnabled}}}'`.

2. **Bring to ready.** Follow PR's [watch](../pr/references/watch.md). Classify every state read
   before dispatching repairs or returning control: failures, comments, conflicts, and commits you
   didn't push go through continue or stop; fixes that continue get one line in your report. A
   wake resumes this step, because the merge request still stands.

   **Handle stops first.** An open `## Provisional` section (`pr_state` blocker) is a stop; a
   merge request alone never clears it. On any stop (including a base mismatch or `## Provisional`
   blocker found on the final read), cancel any armed landing and confirm cancellation (`gh pr
   merge <PR URL> --disable-auto`, or for a queue the `dequeuePullRequest` mutation), leave the PR open,
   use [Show Me](../show-me/SKILL.md) to show the user what happened (including anything that
   landed first), and stop without repairing or landing.

   **Route repairable gaps** (when no stop and no caller-owned repair mode apply). `pr_state` blocks any head
   without a passing `review-fix-loop` status, including after a base update or restack. Read any
   unverified head commits first. Take missing review, missing or stale verification, or
   unverified head commits through PR's Prepare and Review steps, using
   [Review Fix Loop's repair routing](../review-fix-loop/SKILL.md#route-repairs) for a new head of
   reviewed work. Publish any fixes, post the `review-fix-loop` status, and recheck every
   affected layer. Before local history changes, apply
   [Preserve local files](../gh-stack/references/preserve-local-files.md).

3. **Land.** Capture what the user will want to see first with Show Me so `pr_state` is the last
   read before landing.

   **Pre-merge gate:** before submitting any merge, run
   `python3 <pr skill folder>/scripts/pr_state.py <number or URL> --head <verified head>`
   (outside the sandbox, per `watch.md`) on every PR in the set and verify all of the following
   for the whole set:
   - The PR is [ready](../pr/references/watch.md#ready-or-blocked) under that `pr_state` read:
     every `to_settle` item and feedback is settled (including newly arrived items), there is no
     `## Provisional` blocker, and `status` is `ready` (or non-`ready` only from
     `watch.md`-permitted current-head CI dismissals or a user-approved unanswered review
     request).
   - That exact `<verified head>` SHA carries a passing `review-fix-loop` status—required for
     every PR, including docs-only changes, recording current-head review and
     [Show, Don't Tell](../show-dont-tell/SKILL.md).
   - Required verification covers that exact head, and no commits on it are unverified.
   - `baseRefName` is the landing branch, or for a stack layer its parent in the scoped set (any
     other base is a stop).
   - No closing link would close an unfinished issue.

   Name each PR's exact `<verified head>` SHA and passing `review-fix-loop` status before
   submitting the merge. If any PR fails the gate, do not merge—on any stop, handle it per step 2
   and stop; otherwise return the gap to step 2. Land the set only when all of it is ready.

   **Execute and confirm:** follow repository merge settings, protections, and queues, and leave
   branch deletion to cleanup. Name the PR (number and repository, or URL) in every merge call
   and cancellation; bare `gh pr merge` acts on the current branch's PR.
   - **One PR outside a native stack:** use `pull_request_merge` with its repository, number, and
     `expectedHeadSha: <verified head>`, without `auto: true`, when host PR tools are available,
     or `gh pr merge <PR URL> --match-head-commit <verified head>` otherwise. Do not arm
     `auto: true` or `--auto`. Into a merge-queue base this queues the PR. If it arms auto-merge
     instead (checks restarted), cancel it with `gh pr merge <PR URL> --disable-auto`, confirm,
     and return to step 2. If a direct merge fails, read GitHub and return to step 2.
   - **A stack** (every unmerged layer up to the top PR you land, even the bottom alone): submit
     GitHub's stack merge pinned to the top layer's verified head. `gh stack merge` sends no head
     SHA, `gh pr merge` can't take a stack layer, and `pull_request_merge` with `stack: true`
     always sends a merge method, which the API doesn't support for queue merges.

     ```sh
     # merge queue on the base:
     gh api --method PUT repos/<owner>/<repo>/pulls/<top PR>/merge-async \
       -f merge_action=merge_queue -f sha=<top verified head>
     # no merge queue:
     gh api --method PUT repos/<owner>/<repo>/pulls/<top PR>/merge-async \
       -f merge_action=direct_merge -f merge_method=<method> -f sha=<top verified head>
     ```

     While the result's `status` is `pending`, poll
     `gh api repos/<owner>/<repo>/pulls/<top PR>/merge-async/<uuid>`. `merged` or `enqueued`
     means submitted. `failed` means nothing landed: read its message and return to step 2.
     "Stack needs to be rebased" means a lower layer has commits the layer above lacks: restack
     through gh-stack, or, where the project forbids rewriting its PR branches, merge each
     layer's base into it from the bottom up. Either way, take the new heads through step 2
     before you push them.

   These guards check the head only at submission, and for a stack only the top layer's head.
   So before submitting a stack or into a merge queue, confirm that each branch in the set is
   yours, or that every other writer to it (people, threads, automation) has stopped until the
   set merges. If you can't confirm that, return to the caller instead of submitting. A direct
   merge of one PR needs no such check, because GitHub applies its head guard as it merges.

   Confirm with `python3 <pr skill folder>/scripts/pr_state.py <number or URL> --head <verified head>`
   that each PR reports `merged`. Queued work is still pending. While it is queued, a read that
   shows `the head moved` on any PR is a stop: dequeue that PR (`dequeuePullRequest`; the stack
   layers above it leave the queue too) and confirm before anything else. After a failed or
   timed-out submission, read GitHub before you retry. If it reports `state: MERGED` with
   `the head moved`, commits you didn't verify landed; read them and tell the user what landed
   before you finish any issue.

4. **Finish issues.** Check linked or task-scoped issues against their acceptance criteria and
   intended delivery branch. Confirm automatic closure, or close a fully resolved open issue as
   completed with the merged PR link. Keep partial issues, and those waiting on unmerged layers,
   open. Check existing state and comments before posting. An intermediate stack merge doesn't
   prove delivery, because automatic closing links apply only when work reaches the default
   branch.

5. **Clean up.** Use [Cleanup](../cleanup/SKILL.md) for confirmed merges. Pass merge results,
   proven merge-time source heads, branches and bases, worktrees, and known task resources,
   including device installs. Name resources that remaining stack layers still need. A failed issue
   update doesn't stop eligible cleanup.

Report merged and pending PRs, the fixes made along the way, any `Deferred` findings and `Stops`
returned by PR or review steps, issue results, cleanup results, and blockers, and show the result.
The report ends at what landed.
