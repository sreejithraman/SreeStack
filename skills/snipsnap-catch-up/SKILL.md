---
name: snipsnap-catch-up
description: Use to catch up on or triage saved Snip Snap snips for a project, decide what belongs in Issues versus Snip Snap, or clean up done or stale snips. Excludes saving or editing a single named snip, and repo-only issue backlog catch-up.
---

# Snip Snap catch-up

Audit open Snip Snap snips for the current project (or a named list) against
live repository and issue-tracker state, recommend where each snip belongs, and
apply only the Snip Snap or issue-tracker updates the user asks for. You are
done when every open snip in scope has an evidence-backed disposition and every
requested cleanup or move is confirmed.

A catch-up alone is read-only. Leave Snip Snap items, repo issues, branches,
files, and PRs untouched until the user asks to act. This skill triages and
cleans up snips; building selected work belongs to the workflow the user starts
next.

## Check snips against live state

- Use [Snip Snap](../snip-snap/SKILL.md) to list and read open snips for the
  current project (or requested list), including older notes or completion
  evidence so finished work does not look open.
- Check each candidate against the current default branch, recent commits, open
  PRs, and open tracker issues (read `docs/agents/issue-tracker.md` if present;
  otherwise use `gh` with a single bounded list call, capped at 30 issues unless
  a targeted search is needed). Never paginate an unbounded issue backlog.
- Check repo ownership and permission once (`gh repo view --json
  nameWithOwner,owner,viewerPermission,defaultBranchRef` on GitHub). Never file
  issues on an external repo you do not maintain without explicit user
  confirmation.

## Sort what belongs in Issues vs. Snip Snap

Apply Snip Snap's [Save for later](../snip-snap/SKILL.md#save-for-later)
boundary to assign every open snip to one bucket with its snip ID and concrete
evidence (commit, PR, issue `#N`, or file path):

- **Done / already covered:** fixed on the default branch, obsolete, or already
  tracked by an open issue (`#N`). Recommend marking Done.
- **Move to Issues:** concrete repo bug, tech debt, stale doc, missing test, or
  settled work that belongs in the repo's tracker instead of Snip Snap.
  Recommend filing an issue (or adding context to an existing one) and marking
  the snip Done; flag when external-repo confirmation is required.
- **Ready mechanical chore:** small, verifiable maintenance item already in
  Snip Snap with no open product decision. Recommend moving to Issues, or
  flagging it as ready to pick up with its snip ID.
- **Keep to explore:** speculative feature idea or rough direction worth
  revisiting or shaping later.
- **Keep / drop:** personal reminder, non-repo note, or stale/ambiguous snip
  needing a user call.

## Brief the user

Open with counts by bucket and any repo or tracker access gap. List only
non-empty buckets, leading with **Done / already covered** and **Move to
Issues**, with each snip's ID and decisive evidence beside the recommendation.
End with one concrete next step or grouped approval ask.

## Apply requested triage updates

Carry out only the Snip Snap and tracker updates the user authorizes:

- Create or update the replacement tracker issue first (confirming before
  filing on an external repo) and verify the resulting issue URL.
- Mark the source snip Done under Snip Snap's
  [Complete saved work](../snip-snap/SKILL.md#complete-saved-work) rules only
  after its replacement issue exists or its completion is already verified on
  the default branch.
- If the user asks to work on selected snips next, keep those snips Not Done
  and carry their IDs forward under Snip Snap's completion rules.
