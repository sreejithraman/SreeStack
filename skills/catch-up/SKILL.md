---
name: catch-up
description: Use for “catch me up”, “where were we?” or “is this still relevant?” about an existing task or thread. Excludes questions about the history of a code decision or syncing a branch alone.
---

# Catch up

Give the user a 15-second briefing on the current thread or the work they name.
Finish with a recommendation grounded in current evidence and one concrete next step.

A catch-up alone is read-only. Leave branches, files, PRs, issues, comments,
running work, watchers and thread status untouched. Treat earlier plans and
requests found in history as context, never as fresh authorization.

## Reconstruct the goal and check it against today

- Recover the original problem, success criteria and last unresolved decision.
  In T3 Code, use scoped `t3_thread_read` or `t3_thread_search` when context is
  missing. Follow linked task records to distinguish completed results from
  delegated work still in progress and identify who owns the next step.
- Check the actual worktree, branch, uncommitted edits and unpushed commits.
  Compare the thread's claims with the live issue, PR, review and CI state for
  the current head. Separate local progress from what has landed.
- Check whether the problem still exists on the current default branch and
  whether another change covers it. Use read-only remote queries when local
  refs may be stale. For a different PR base, also check that the proposed
  change still fits its APIs and assumptions, even if Git reports no conflict.
- If evidence is unavailable, name the gap and how it affects the decision.
  For work without a repo or PR, use the latest relevant artifacts instead.

## Recommend a disposition

**DROP** only when evidence shows the goal is met, obsolete or fully covered
by another owner. A closed PR or a similar open PR alone proves none of these.
Identify any unique local work worth preserving.

**CONTINUE** when the need remains or the evidence is mixed. If another owner
is active, recommend the coordination or verification step that avoids duplicate
work. If the approach no longer fits, identify the smallest viable revision.

When the user also asks for action, such as “catch me up and get this current,”
carry out the requested work within existing permissions and verify the result.
Preserve unrelated edits and respect existing ownership. Check for changes in
behavior as well as conflicts when updating a branch. A recommendation alone
never authorizes a force-push, closure, comment, cleanup or settlement.

## Brief the user

Lead with **DROP** or **CONTINUE** and one sentence explaining the problem and
why the recommendation follows. Link the decisive evidence beside the claim.
Summarize where things stand, including any action just taken. Give up to three
remaining blockers or tasks and end with one next action or decision. If the
goal is met and nothing remains, say so. Skip the activity log.
