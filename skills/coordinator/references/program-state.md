# Program record and CLI

Specs, tickets, snips, PRs, and user decisions stay in their existing tools. `program.json` is the
program's single coordination record, kept in its own git repo at
`${XDG_STATE_HOME:-~/.local/state}/coordinator/programs/<YYYY-MM-DD>-<slug>/record/program.json`
(with a `reports/` subfolder, outside any project repo or worktree so cleanup never wipes it;
`coordinator init` enforces this and populates `.git/info/exclude`). `HEAD` is authoritative; the
git log is its history.

In a new [T3 ensemble](ensembles.md), `chief` is Operations. The pinned conversation
reads HEAD and Operations confirms visible replies. Delivery state in the local Git directory
stays outside `program.json` and the private inbox.

**One writer:** owners write only `reports/<ID>.md`. Only the current coordinator writes
`program.json`; `coordinator` enforces `chief` on `init`, writes, `status`, `--turn-end`, and
`--heartbeat` whenever caller identity is known (`T3CODE_THREAD_ID` wins and refuses a conflicting
`--chief-id`; outside T3, `--chief-id` is used) and `chief` is a thread link (a non-link `chief`
warns with the repair command and proceeds).

## Record commands

Run `status --brief` to group actions by ID and see changes since the last passing
`status --turn-end`. Heartbeats and repeated briefings preserve this baseline.

For repeated failures, use `coordinator failure --work W1 --incident build-5 --kind provider --event attempt-1` with stable, non-sensitive IDs. Reuse the event ID for a replay. Choose provider, ci, unknown-owner, tooling, credentials or approval. This records advice in status. Only retry safe reads within the grant. Reconcile uncertain effects first, respect holds and approvals, and change approach after two retries. Close with `failure --work W1 --incident build-5 --resolve`. Use a new incident ID for a recurrence.

Run from this skill's folder as
`bin/coordinator <command> --state /absolute/path/record/program.json ...` (`init` defaults
`--state`; `programs` is read-only and takes no `--state`; add `--next "<action>"` on write commands
to update `next` in the same commit; run `<command> --help` for full flags):

| Event | Command |
| --- | --- |
| Create a new program | `init --title "<t>" --goal "<g>" --chief <thread link> --request "<text>" [--slug <slug>]` (omitting `--state` creates the default `.../record/program.json` and prints `created <path>`) |
| List program folders and prune readiness | `programs [--root <dir>] [--json]` |
| Set/update grant, landing scope, heartbeat ID, or page URL | `grant [--source "<msg>"] [--start "..."] [--resolve "..."] [--user "..."] [--heartbeat "..."] [--landing "..."] [--hosting <url>]` |
| Add, update, scrap, or rebase a work row | `work --id W1 [--add --title "<t>" --repo "<r>" --finish-line land] [--blocked-by W0] [--provisional-basis "..." --provisional-clears "..." --provisional-on W0] [--scrap \| --rebase-onto main [--stack-on L1]] [--decision D1 --option 1 --answer-source "<msg>"]` |
| Fold a finished result under the newer one that replaces or includes it | `work --id W1 --covered-by W2` (or `--clear-covered-by`) |
| Owner started or adopted | `start --work W1 --owner "Retry owner" --session <thread link> [--mode top-level\|delegated\|adopted] [--replace]` |
| Owner report arrived | `report --work W1` |
| User answered a decision | `answer --decision W6-D1 --option 1 --source "<msg>" [--remember "<rule>" --covers "<class>" --picks "<pick>" [--expires YYYY-MM-DD]]` (or `--text`, `--pasted` on stdin) |
| Manage standing approvals | `approval --list` or `approval --add --source "<msg>" --text "<rule>" --covers "<class>" --picks "<pick>" [--expires YYYY-MM-DD]` or `approval --revoke <ID>` |
| Attach pictures to an untriaged or open decision | `picture --decision W6-D1 --shape before-after --image /abs/a.png --image /abs/b.png --caption "After"` (or `--option 2 --image /abs/shot.png`) |
| Coordinator settled a decision under triage | `resolve --decision W6-D2 --option 1 --basis "<why reversible; approval ID or source>"` |
| Escalate a reserved-class ask to the Inbox | `escalate --decision W6-D2 --class <destructive\|spend\|access\|outward\|product\|grant\|human-only\|grant-user> --why "<reason>" [--option "<label>" --effect "<text>" ...] [--meanwhile "..."] [--recommendation "..."]` |
| Bounce an incomplete or self-serviceable ask | `bounce --decision W6-D2 --missing "<what the owner must check, fix, or do itself>" [--hold \| --unblock]` |
| Reopen a settled decision | `reopen --decision W6-D2 --why "<reason>" [--block W1:landing]` |
| Withdraw a decision | `withdraw --decision W6-D2 --why "<reason>"` |
| Passed answers or bounces to affected owners | `applied --decision W6-D1` |
| Release or update a landing | `land --work W1` or `land --landing L2 --to submitted\|cancelling\|landed\|withdrawn [--note "<why>"] [--takeover]` (`--takeover` only for `cancelling`, `withdrawn`, or `landed`) |
| Record or clear a wait | `wait --on "<what>" --event "<ends it>" [--work W1] [--clear]` |
| Add or route a discovery / deferred follow-up | `discovery --id W1-F1 --route "<work ID \| snip ID \| issue \| declined>" [--reply-sent]` (or `--add ...`, or `--id W1-F1 --reply-sent`) |
| Transfer coordinator ownership | `move --chief <new thread link> [--takeover]` (does not prompt to publish) |
| Check forge/threads and verdict | `status` (also `--heartbeat`, `--turn-end`, `--json`, `--exit-code`) |

Each write command stamps ISO UTC times from its own clock, validates the program,
commits, and stages `command-center.next.html` (`programs` and `approval --list` are read-only; `status` updates
observations and `seen` state as needed; `move` commits `chief` without staging a page). A refusal
changes nothing. If it refuses over an uncommitted `program.json` change, show the output of `git diff HEAD -- program.json` to
the user and settle it before building on it (`coordinator validate --pictures` + commit to keep, or
`git checkout HEAD -- program.json` to discard).

**Never reuse IDs** (even withdrawn or scrapped ones). Store returned T3 thread links verbatim.

## Page copy

The command center is written for a human scanning on a phone, **not** as coordinator memory or a
compaction scratchpad. Use names people recognize in text shown on the page, and keep opaque IDs in
structured fields unless the reader needs one to find something.

- **`next`:** replace on every update — never append. Write **one short line (at most 280
  characters, enforced by `coordinator`)** naming only what happens next (plus cadence/wake trigger
  when waiting). Put commit SHAs, CI run IDs, test counts, and play-by-play history in git commits,
  `work` rows, and `reports/`, never in `next`.
  - Good: `Waiting on PR #412 review and your font choice in the Inbox (10m heartbeat; PR watch wakes sooner).`
  - Bad: appending landed SHAs, CI run numbers, or multi-paragraph forensic recaps into `next`.
- **`goal` and `finishLine`:** 1–2 plain sentences of user outcome and landing policy.
- **`work[].description`:** 1–2 plain sentences of what the outcome delivers for the user — not its
  title, current status, or implementation internals.
- **Inbox** asks one short question. Put the deciding fact in the first `context` item,
  ideally one sentence. Give each option a verb and a short `effect`. Keep costs, risks
  and reversal limits visible there. The list previews the first fact. The full page
  shows evidence, context, reasoning, links and what continues. Avoid repeating the
  same point across these fields.

## Keep Reviews short

Reviews lists work ready for review, then finished work, each newest first. When an outcome finishes or reaches a stop, compare it with the
results still in Reviews and clear what it makes redundant:

- **`done` or `landed`, and replaced or included:** fold it with `work --id <older> --covered-by <newer>`. Use this
  for an earlier build of the same app, or a small fix the user will see while reviewing the newer
  result. The page shows one card. Once the newer result is finished, the user marks them reviewed
  together. An unfinished cover takes effect once it can be reviewed.
- **Still open and wanted,** including a shown Try or a PR waiting on the user: leave it, even if a
  newer result builds on it. Only finished work folds.
- **Unfinished and no longer wanted:** settle its PR, owner and open decisions, then use `--scrap`.
  Scrapping still needs the authority it always did.
- **Separate changes:** leave them apart, even in one repo or PR stack. If the user would judge them
  differently, folding one hides it.

Fold only from evidence in the record, never from similar titles alone. Folding keeps the record,
the evidence and the finish date. The page itself hides changes whose PRs all closed unmerged and
moves work finished over a week ago into a collapsed list.

## Missed or blocked follow-ups

For a missing deferred PR reply, have the owner add the GitHub thread ID to
`followups[].thread`. Run `coordinator report` to keep the reply pending. For other prose-only
findings, use `discovery --add --origin … --work … --text … --evidence …`.

If permission or a tracker is missing, add an open [Inbox decision](decisions.md#inbox-items)
with `"holdsDiscoveries": ["W1-F1"]` (list all affected IDs) using the hand edit below.
Use `"blocks": []` if no outcome is blocked. Routing and replies resume when the decision closes.
Check authority before acting and record the actual issue, accepting owner or reason to drop.

## Rare hand edits

For fields with no CLI flag yet (new coordinator-authored decisions,
`corrections`, `requirements`, `directions`,
`revisits`, `tickets`, `owner.resources`/`handled`/`tasks`), edit `program.json` in
place — never regenerate the whole file — using `date -u +%Y-%m-%dT%H:%M:%SZ` for timestamps:

1. Check `git -C /absolute/path status --porcelain -- program.json` is clean.
2. Edit in place; check with `bin/coordinator validate --state /absolute/path/program.json --pictures`
   (which enforces all keys, enums, state/layer invariants, and picture hashes).
3. Review `git -C /absolute/path diff -- program.json`, commit naming the event, then render with
   `bin/coordinator render --state /absolute/path/program.json --page /absolute/path/command-center.html`.

To add a picture by hand, copy it into `files/<first 16 hex of sha256>.<ext>` and commit it with
`program.json`. Print a decision's current revision at `HEAD` with
`bin/coordinator revision --state /absolute/path/program.json --decision <decision ID>`.

## Owner reports

Each owner starts `reports/<ID>.md` with a fenced `json` block (`coordinator report` reads it), then
writes prose per [Implement's caller report](../../implement/references/caller-report.md):

```ts
type ReportBlock = {
  outcome: string; // work ID
  state: "planned" | "building" | "shown" | "in-review" | "ready" | "unknown"; // never terminal
  finishLine?: "land" | "try" | "pr-review" | "pr-draft"; // recorded only when row has none
  layers?: { id: string; branch: string; status: "local"|"draft"|"open"|"ready"|"merged"|"closed";
    url?: string; head?: string; base?: string; stackedOn?: string }[]; // bottom first; repeat merged layers unchanged
  proof?: { assertion: string; verdict: "pass"|"fail"|"blocked"|"untested"; url?: string }[];
  shown?: { label: string; url: string; access?: string; image?: string }[]; // image: abs path
  asks?: { id: string; question: string; phase?: "start"|"access"|"proof"|"acceptance"|"landing";
    dueAt?: string; // ISO timestamp with time zone for a real decision deadline
    supersedes?: string; // prior untriaged, open, or bounced single-outcome ask ID from this report to withdraw atomically
    context?: string[]; pictures?: { shape?: "side-by-side"|"before-after"|"sequence";
      images: { image: string; caption?: string }[] };
    meanwhile?: string; recommendation?: string;
    options?: { label: string; effect: string; image?: string; recommended?: boolean;
      reversible?: boolean }[];
    weight?: "quick"|"judgment"; links?: { label: string; url: string }[] }[];
  followups?: { id: string; text: string; evidence?: string;
    impact?: "unrelated"|"shared-contract"|"requested-scope"; thread?: string }[];
  waits?: { on: string; event: string }[];
  blocked?: string | null; // null clears it
};
```

For landed, done, or scrapped work, `report` accepts only delayed `followups`. It refuses reports
without them and ignores all other updates so the work stays closed.
For active work, each present field replaces that part of the row. An empty list clears it.
Omitted fields stay unchanged.
`report` copies referenced absolute picture paths into `files/` by content hash and commits them,
ingests new `asks` with `status: "untriaged"` (keeping `status` `runnable` and blocking publishing
until triaged with `resolve`, `bounce`, or `escalate`), and ingests new `followups` into
`discoveries` with `status: "open"` (`route: "pending"`), which makes `status` return `runnable`
until routed via `coordinator discovery` or held by an open Inbox decision.
`report` cannot mark a layer merged — run `status` afterward to read merges from GitHub. Record
prose-only report fields (`owner.resources`, `owner.handled`, `owner.tasks`, `provisional`) when
present.

## Status verdicts and invariants

`status` reads PRs via `gh` and owner/coordinator threads via the T3 CLI, updates `owner.seen` and
`checkedAt` when facts move or at least half the stale window has elapsed (skipping empty
`status: checked` commits), warns once `chief` grows large (400 runs or 8,000 items) or times out,
and returns one verdict (`runnable`, `working`, `waiting`, `done`) with a digest. Key rules
enforced by the native CLI:

- **Halting vs. non-halting phases:** `start`, `access`, and `proof` halt work; `acceptance` and
  `landing` let building/proof continue (and cover a shown Try or ready stop).
- **Runnable triggers:** untriaged owner asks (`triage ask`), unstarted ready rows, idle owners with
  no wait/blocker/halting decision, unapplied answers or bounces, discoveries needing routing or a reply
  (`reply: "pending"`) unless held by an open decision, or a
  reversible recommended decision halting startable work (provisional start). `status` also flags
  `buried blocker` in `attention` whenever non-planned `work.blocked` is set without an open or
  untriaged decision covering it.
- **Dead base:** an outcome that was `scrapped` or whose layers are all `closed` without landing.
  Active dependents resting on it require a halting scrap-or-rebase decision, resolved atomically
  with `coordinator work --scrap` or `--rebase-onto` plus `--decision`.
- **Outcome states:** `planned`, `building`, `shown` (Try with `results`), `in-review`, `ready`
  (provisional allowed only for requested `pr-draft` or `pr-review`, never `land`), `landed`,
  `scrapped`, `unknown`. Support rows use `planned`, `building`, `done`, `scrapped`, `unknown`.
