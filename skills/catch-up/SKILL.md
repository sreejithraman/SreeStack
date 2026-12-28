---
name: catch-up
description: Use for “catch me up”, “where were we?” or “is this still relevant?” on a task or thread. Excludes code history, branch sync alone, issue backlogs, and project snip triage.
---

# Catch up

Give a 15-second briefing on the current thread or the work the user names.
Judge the original goal against what is true today.

A catch-up alone is read-only. Leave branches, files, PRs, issues, comments,
running work, watchers and thread status untouched. Treat earlier plans and
requests found in history as context, never as fresh authorization.

## Reconstruct the goal and check it against today

- Recover the original problem, success criteria and last unresolved decision.
  In T3 Code, use `t3_thread_search` or read the parent thread with
  `t3_thread_read` when context is missing. Identify delegated work and its
  owner from parent history, task metadata and already delivered results.
  Don't poll running tasks or read undelivered child results through thread
  or task tools. Reading a final result can mark it delivered.
- Check the actual worktree, branch, uncommitted edits and unpushed commits.
  Compare the thread's claims with the live issue, PR, review and CI state for
  the current head. Separate local progress from what has landed.
- Check whether the problem still exists on the current default branch and
  whether another change covers it. Use read-only remote queries when local
  refs may be stale. For a different PR base, also check that the proposed
  change still fits its APIs and assumptions, even if Git reports no conflict.
- If evidence is unavailable, name the gap and how it affects the decision.
  For work without a repo or PR, use the latest relevant artifacts instead.

## Choose one verdict per thread

- **DROP** only when the goal is met, obsolete or fully covered by another
  owner. A closed PR or a similar open PR alone proves none of these. Flag
  unique local work worth preserving.
- **RETHINK** when new evidence changes the scope or undermines the plan.
  Name the assumption that changed and the smallest viable revision.
- **READY** when the plan still fits, prerequisites are verified and only
  approval or execution of the agreed action remains. Name that action.
- **CONTINUE** when work, coordination or verification remains. If evidence
  is mixed, give the check that would settle it. Avoid duplicating active work.

## Brief the user

Lead with the verdict and one sentence linking the decisive evidence to the
goal. End with one concrete next step or decision, or say nothing remains.
Aim for 60 words per thread unless the user asks for detail. Include only
blockers that affect the decision. Skip the activity log.

When the user also asks for action, such as “catch me up and get this current,”
carry out the requested work within existing permissions and verify the result.
Preserve unrelated edits and respect existing ownership. Check for changes in
behavior as well as conflicts when updating a branch. A recommendation alone
never authorizes a force-push, closure, comment, cleanup or settlement.
Report the verified result and any remaining blocker.
