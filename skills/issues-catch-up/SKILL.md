---
name: issues-catch-up
description: Use to catch up on or triage a repository's open issues page, check which issues are already fixed, stale, in flight, or ready to work, or orient on an external repo's issues. Excludes catching up on a single task or thread, and triaging Snip Snap snips.
---

# Issues catch-up

Give a fast, evidence-backed briefing on a repository's open issues against the
current default branch, open PRs, and live code without exhausting API limits
or mutating someone else's tracker. You are done when every inspected issue has
an evidence-backed grouping, the inspected count versus total open count (and
any filter) is stated, and no issue or repo state changed unless explicitly
requested.

A catch-up alone is read-only. Never close, comment on, edit, label, assign, or
start implementing issues until the user explicitly asks. This skill audits the
issues backlog and applies requested tracker updates; building or shaping
selected issues belongs to the workflow the user starts next.

## Bound the scan and check ownership

- Resolve the tracker first: read `docs/agents/issue-tracker.md` when present;
  otherwise default to GitHub via `gh`.
- Check repo ownership, permission, default branch, and open issue total once
  (`gh repo view --json nameWithOwner,owner,viewerPermission,defaultBranchRef,issues`
  on GitHub).
- **Respect API and context limits:** fetch open issues in one bounded list
  call (default cap: 30 most recently updated open issues, unless the user
  passes a narrower filter such as a label, milestone, author, assignee, search
  query, or specific issue numbers) and open PRs in one bounded list call.
  Never paginate an entire large backlog unasked.
- **External or non-maintained repos** (no write, maintain, or admin
  permission, or someone else's repo): stay strictly read-only and never
  recommend closing, labeling, or editing other people's issues. If no filter
  was given and open issues exceed the cap, default to the user's own issues
  (`--author "@me"` / `--assignee "@me"`) or ask what topic or label they care
  about instead of summarizing someone else's whole tracker.
- **Deep-read selectively:** fetch comment threads, recent commits, or code on
  the default branch only for issues that look closeable, duplicated,
  contradicted by current code, or central to the user's question. Never fan
  out per-issue API calls across the whole list.

## Group inspected issues

Back every claim with concrete evidence (commit SHA, PR `#N`, file path, or
blocking issue). A closed or open PR alone does not prove an issue is resolved;
check whether the behavior or fix actually landed on the default branch.

**In a repo you maintain**, omit empty buckets and group into:

- **Closeable:** already fixed on the default branch, obsolete because the code
  or product moved on, or duplicate of another issue.
- **In flight / stalled:** linked open PR, active or stale assignee, or open
  blocker.
- **Ready to build:** settled requirements and verifiable outcome (separate
  quick mechanical wins from larger work).
- **Needs shaping / decision:** vague scope, missing acceptance criteria, or
  open product call.
- **Out of place:** speculative brainstorming or personal notes cluttering the
  tracker (recommend closing, or saving the idea to
  [Snip Snap](../snip-snap/SKILL.md) first if the user wants to keep it).

**In an external or non-maintained repo**, frame for a contributor or user
instead: **Your issues & PRs** (status, waiting replies, or already fixed
upstream), **Relevant active / in-flight issues**, **Already fixed on the
default branch / superseded** (to avoid duplicate work), and **Candidates to
pick up or watch**.

## Brief the user

Open with one line stating the repo, inspected vs. total open count (e.g.,
*"Checked 30 of 184 open issues — most recently updated"*), any filter used,
and whether the repo is maintained or external read-only. If truncated, suggest
the highest-value filter to inspect further. Present the non-empty buckets with
issue `#N` links and one-line evidence per item, and end with one concrete next
step or grouped approval ask.

## Apply requested tracker updates

Apply closes, comments, labels, or moves to Snip Snap only when the user
explicitly requests those specific actions. When moving a speculative idea out
of the tracker, save it to Snip Snap and confirm the saved ID before closing
the issue. On external repos, never post comments, close, or edit issues unless
the user explicitly approves that outward-facing action.
