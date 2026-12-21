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
- Check candidates against the current default branch, recent commits, open
  PRs, and open tracker issues using
  [Issues Catch-up's bounded scan](../issues-catch-up/SKILL.md#bound-the-scan-and-check-ownership)
  for tracker resolution, ownership checks, and bounded listing (the
  external-repo action rules below still govern snip triage).
- When the bounded list did not cover all open issues (or on an external repo
  scoped to your own issues), run one targeted search per **Move to Issues**
  candidate (`gh issue list --state all --limit 10 --search "<key terms>"` on
  GitHub) before recommending filing, so you do not create duplicate issues.
  If a search still cannot rule out a duplicate, report it as *not found in N
  inspected* rather than *untracked*.

## Sort what belongs in Issues vs. Snip Snap

Apply Snip Snap's [Save for later](../snip-snap/SKILL.md#save-for-later)
boundary and assign every open snip to the **first** matching bucket, with its
snip ID and concrete evidence (commit, PR, issue `#N`, or file path):

1. **Done / already covered:** fixed on the default branch, obsolete, or
   already tracked by an open issue (`#N`). Recommend marking Done.
2. **Move to Issues:** concrete repo bug, tech debt, stale doc, missing test,
   or settled work that belongs in the repo's tracker instead of Snip Snap
   (tag mechanical maintenance items with no open product decision as ready).
   Recommend filing an issue (or adding context to an existing one) and marking
   the snip Done; flag when external-repo confirmation is required or when no
   tracker is available.
3. **Keep to explore:** speculative feature idea or rough direction worth
   revisiting or shaping later.
4. **Keep / drop:** personal reminder, non-repo note, or stale/ambiguous snip
   needing a user call.

## Brief the user

Open with counts by bucket and any repo or tracker access gap. List only
non-empty buckets, leading with **Done / already covered** and **Move to
Issues**, with each snip's ID and decisive evidence beside the recommendation.
End with one concrete next step or grouped approval ask.

## Apply requested triage updates

Carry out only the Snip Snap and tracker updates the user authorizes:

- Create or update the replacement tracker issue first and verify the resulting
  issue URL. On an external or non-maintained repo, never create or comment on
  an issue unless the user explicitly approves that specific outward-facing
  action; if unapproved or when no tracker is available, keep the snip Not Done
  and report it unfiled with the reason.
- Mark the source snip Done under Snip Snap's
  [Complete saved work](../snip-snap/SKILL.md#complete-saved-work) rules only
  after its replacement issue exists, its completion is verified on the default
  branch, or the user explicitly approves closing an obsolete or dropped snip.
- If the user asks to work on a snip next without moving it to an issue, keep
  that snip Not Done and carry its ID forward under Snip Snap's completion
  rules. If they move it to an issue and work on it next, mark the snip Done
  once the issue is verified and track the work through the issue.
