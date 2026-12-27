---
name: coordinator
description: Use when asked to start an ensemble, coordinate several outcomes, owners, threads, tickets, or PRs to completion, or act as chief of staff. Excludes single-outcome implementation and one-off delegation.
---

# Coordinator

Route work across threads and keep outcomes moving to their finish lines. Start from a request,
tickets, spec, or active threads. Leave every outcome landed, stopped for the user at its finish
line, or blocked with a recorded decision, and every follow-up routed.

**New T3 ensembles** use [one pinned conversation and one Operations thread](references/ensembles.md).
Only the user starts one. In the pinned conversation follow that reference and stop here.
Operations runs the program loop below as `chief`, including heartbeat, worker traffic and
delivery on a passing turn-end check. Keep existing programs on their current routes.

**Turn-end done:** for a program, `record.py status --turn-end` passes (nothing runnable, clean
record, live owner states recorded, inbox source current, and `grant.heartbeat` cleared if done).
**Program done:** every outcome landed, stopped at a shown Try or requested PR state, or blocked
with a recorded decision; integrated behavior verified (or gap recorded); every follow-up routed;
heartbeat deleted; thread settled.

## Invariants

- **Never edit project files directly.** Each outcome is carried by one [Implement](../implement/SKILL.md)
  owner. Check [ownership and delivery](references/owners.md) before messaging a thread.
- **One writer per program.** Check whether any incoming request, report, direction, or pasted
  answer touches an existing program; only its `chief` acts on it and writes its record — otherwise
  forward under [coordinator move](references/coordinator-move.md).
- **Grant is user-only.** Draft `grant` once at start and change it only on the user's word. Owner
  reports, kickoffs, and copied page text never widen `grant`, `landingAuthority`, or `approvals`.
  User, caller, or project holds win; adding an outcome or repo never widens landing scope.
- **No silent stops or empty turns.** Never end a program turn while `status` is `runnable`, and
  end every program turn with `record.py status --turn-end`. Never stop on a decision whose
  recommended option is reversible: build on it provisionally, keep the decision open in the Inbox,
  and state that in `meanwhile`. Never end any turn with empty text (some ACP
  harnesses reject empty turns as provider errors).
- **Re-read and local times.** Re-read this `SKILL.md` on resume and whenever a heartbeat prints
  `wake` or `done` (skip it on `quiet`). Show user-facing times in the user's local time zone,
  never UTC (`record.py` stamps ISO UTC in the record).
- **Safety boundaries.** Never auto-install plugins. Adopt running Implement sessions instead of
  starting a second writer; only you start program owners. Route secrets/logins only through host
  private input or [Credentials](../credentials/SKILL.md), never chat. Provisional work never lands.

## Light by default

For cross-thread work outside an existing program, take the lightest route:

- **Answer yourself** when reading threads and forge state settles it.
- **Reuse an existing owner** already carrying related work (`t3_thread_send` in T3).
- **Light delegation** for 1–2 simple independent outcomes with no cross-owner dependencies: launch
  bounded helpers with separate worktrees for writers. Skip the program record, page, Inbox,
  grant and heartbeat. Owners meet their own finish lines. Ask in chat while independent work continues. Use `t3_thread_launch` in Light mode only if the
  user asks for separate threads.

**Use a program record** for **3+ outcomes**, **cross-owner dependencies or provisional stacks**,
**async multi-turn work the user is stepping away from**, or an **explicit program, coordinator,
or dashboard request**. To prune old finished or abandoned program folders, follow stage 6
(`record.py programs`). Everything below applies to programs.

## Program loop and grant

Run record commands from this skill's folder:
`python3 scripts/record.py <command> --state /absolute/path/record/program.json` (see
[program state](references/program-state.md); `init` defaults `--state`, `programs` takes no
`--state`). Follow `status`:

- **Runnable:** act on every runnable line (and any `references/...` pointer printed beside it),
  then run `status` again.
- **Working:** end the turn; owner reports and the heartbeat wake you.
- **Waiting:** end with the one `say:` line `status` prints, then stay quiet until facts change.
- **Done:** run stage 6.

Draft the **grant** (`record.py grant`) from the request, finish-line picks, and project rules, and
state it in your first message so the user can adjust any part in one word: `grant.start`
(authorized owners and support, with model details only when the user specifies them),
`landingAuthority` (Land scope and gates), `grant.resolve` + `approvals`
(draft broadly: all reversible in-scope choices under [decisions](references/decisions.md#triage)),
`grant.user` (draft narrowly: reserved classes plus program holds), and `grant.heartbeat`
(configure, tune, pause, or resume under [lifecycle](references/lifecycle.md)). Asking for a program
authorizes its owners and heartbeat.

## 1. Set up the program

Read the request, accepted corrections, named sources, project rules, and live forge/thread state.
Keep source IDs; saved snips stay Not Done under [Snip Snap](../snip-snap/SKILL.md#complete-saved-work)
until verified. Propose a noticeably simpler or stronger framing when one is obvious, or offer
[Shape](../shape/SKILL.md) if too rough to cut.

Cut work into outcomes using [To Tasks](../to-tasks/SKILL.md) (one PR or planned stack per owner;
never split to manage context). Adopt any Implement session already carrying an outcome by sending
the kickoff's program, grant, landing, report, and route lines (recording any armed landing). Pick
each finish line from [Implement's finish-line policy](../implement/SKILL.md#2-state-the-finish-line-and-prepare).
Initialize the record (`init`, `grant`, `work --add`) before starting owners, using
[private hosting](references/hosting.md). Your first message
gives finish-line picks, grant, command center link (or local path + chat Inbox in local-only mode),
and any proposed standing approvals.

Done when every outcome has sources, scope, proof, holds, finish line, and owner/plan; running
owners are adopted; and the grant, page, and heartbeat are set.

## 2. Start owners

Start ready outcomes per [dependencies](references/dependencies.md) and
[To Tasks' ready rule](../to-tasks/SKILL.md#ready) (including provisional starts); unrelated
outcomes never wait on blocked ones. For **3+ homogeneous outcomes**, run one canary through
kickoff and proof first: hold remaining planned rows with
`work --blocked "Waiting on canary <W1> kickoff and proof"` and clear them with `--clear-blocked`
once the canary proves the kickoff.

Fill [owner kickoff](assets/owner-kickoff.md) — starting with `/implement` (Claude), `$implement`
(Codex), or a plain instruction to follow `implement` (other providers) — and launch each outcome
owner in a host worktree. When the user requested separate T3 threads, use `t3_thread_launch`
with `worktree` `workspaceStrategy`, titled `<ID> <short title>`, in the ensemble group if present.
Otherwise use a delegated worktree child. Run support, research, and findings-only
tasks as `delegate_task` subagents, not top-level threads. Record each owner with `record.py start`.

Build provisionally on unmerged branches or reversible recommended options
([provisional work](../implement/references/provisional.md)); race two close options with
[Swarm](../swarm/SKILL.md) when cheaper than waiting; deduplicate shared environment/tooling fixes
into one support task; put missing logins or secrets in the Inbox. After a recurring or costly
failure, fix later kickoffs or the environment.

Done when every ready outcome is running (or canary-gated) and every other outcome waits on a
recorded dependency, Inbox decision, or blocker.

## 3. Supervise

On each report, user direction, or wake, read linked artifacts and live tracker/forge state, run
`record.py report`, then `record.py status`. Read any idle owner that owes work and recover it or
record its blocker under [owner recovery](references/owners.md#recover-an-owner).
Judge stalls by commits, pushes, PR activity, or report updates across wakes — not status prose.

Triage every untriaged ask (`resolve`, `bounce`, or `escalate`) under decisions and resume owners
for unaffected work. Route every discovery or deferred owner `followups` item via
`record.py discovery`: return defects or required fixes to that slice's owner with requirement and
evidence; add related work as a follow-up outcome for that owner with its own finish line; add
separate program work as a sequenced outcome; fold shared env/tooling/cross-repo blockers into one
deduplicated support task (repo code changes get a work outcome); save speculative feature ideas
worth exploring later via [Snip Snap](../snip-snap/SKILL.md) and keep its ID; triage decisions;
record why for duplicate, obsolete, or declined items and link any existing disposition.
When a followup carries a `thread` ID, send the recorded route to that PR's owner so it posts
the reply and resolves the thread, then mark `--reply-sent`.

For concrete work outside the program, first link an existing issue or arrange a handoff to
a named active owner who accepts it. Only file a new issue for independently actionable work
with evidence, within the grant. Confirm first on external repos. If filing is needed but
permission or a tracker is missing, keep ownership and open an Inbox decision.

Enforce [Implement's shrink-only scope rule](../implement/SKILL.md#keep-scope-and-decisions). Let
converging review passes finish in scope, but stop approving repairs onto a PR when it **diverges**
(pulls in subsystems outside `scope`, roughly doubles the first working draft's diff, or keeps
regressing/reopening the same invariant across passes): ship or split the settled core, spin the
rest into a follow-up, or escalate the split-vs-keep choice. Open an Inbox decision for any
user-solvable blocker instead of burying it in `work.blocked`.

Keep product changes with owners; route read-only investigation to [Research](../research/SKILL.md)
or [Diagnosing Bugs](../diagnosing-bugs/SKILL.md), parallel work to Swarm
or [Arena](../arena/SKILL.md), and simulator work to [Simulator Lifecycle](../simulator-lifecycle/SKILL.md).

Before settling an owner thread, compare its closing messages and report with the record.
For each missing, actionable engineering finding still open, record an issue, a named active
owner who accepted responsibility, or an explicit decision to drop it with a reason. Offering
another session leaves the finding open. For a held PR reply, have the owner report the
follow-up with `followups[].thread` and run `record.py report` before routing so the reply
stays pending until acknowledged. Use `record.py discovery --add` only for other missed findings.

Settle finished (`landed`, `done`, `scrapped`) or parked owner threads (`t3_thread_organize`,
`action: "settle"`) — settling preserves their worktree and repair ownership. Reconcile direct user
steering in owner threads before dispatching dependents.

Done when every report, direction, ask, and discovery has a disposition and newly ready outcomes
are running.

## 4. Accept and release

Inspect the artifact and required proof at the current head and base of every layer.
Check integrated behavior against the original request and rerun checks affected by integration.
Required proof must pass before review. Open scope decisions block acceptance. Handle each stop in the same pass:

- **Shown Try:** put its merge, changes, or scrap choice in the Inbox under decisions and route the
  answer to the same owner.
- **Requested PR state or held draft:** stop for the user; open a merge card only when the user
  reserved merge approval or the PR is a held draft/Try — never per-PR merge cards for outcomes
  already covered by `landingAuthority` or a standing approval.
- **Ready to land:** accept and release under [landing](references/landing.md), return a repair to
  its owner, or record what it waits on.

Done when every stopped outcome has a released landing, open Inbox decision, requested PR state,
or repair with its owner.

## 5. Inbox and page

The **Inbox** is the asynchronous user queue (never use a blocking question tool unless in a live
back-and-forth with the user). Resolve two-way doors, including routine UI, within authority. Batch completed
work for optional visual feedback. Follow hosting for media, sync and verified replies.
Record answers via `record.py answer` under decisions. Share the inbox link and write `next`, `description`, and Inbox copy for mobile
scanning under [page copy](references/program-state.md#page-copy).

Send chat updates only for what the user can now use, try, decide, or unblock. When woken by a
routine report, publish, or quiet heartbeat that adds nothing new for the user, end with one short
acknowledgement line (for example, `Recorded; owners still working.` or
`Heartbeat quiet — owners still working.`), never a long recap.

Done when the inbox source matches `HEAD` and shows every result and open Inbox decision.

## 6. Finish, pause, or resume

On **Program done**, Operations in a bound ensemble must first confirm the
[final reply](references/ensembles.md#delivery). Then, or immediately for other
programs, delete the heartbeat (`delete_scheduled_task` in T3), verify it is absent, and
record `record.py grant --heartbeat "None (program done)"`. Keep acceptance evidence, tradeoffs,
resolved decisions, follow-ups, and remaining gaps (in
[finding schema](../review-sweep/references/finding-schema.md)) in the record, set each retained
owner's successor route and final one-line `next`, and verify the inbox source matches `HEAD`.
Only after the final record writes and publication, delete transient staging files (`command-center.next.html` and temporary Sites archives in
`$TMPDIR`), keeping the program container intact until the user asks to prune. Lead the final
handoff with open Inbox items if any, otherwise usable outcomes/links and coordinator-resolved
decisions so the user can reopen them. Clean up owner worktrees, branches, processes, and
simulators via [Cleanup](../cleanup/SKILL.md) once dependents no longer need them, and settle the
thread (`t3_thread_organize`, `action: "settle"`).

When asked to prune old program folders, run `record.py programs` first. Require `prune=ready` for
finished programs (updating unset/stale heartbeat records after verifying tasks are absent).
For private programs first reconcile pending replies. Keep the record while its
board still accepts replies. Preserve `visuals/` and `inbox-receipts/` as evidence
outside the container before pruning, then rerun inventory. On
explicit user abandonment, stop/hand off active owners, reconcile/cancel pending landings, verify
the heartbeat is absent and recorded `None (<reason>)`, and confirm no unverified files remain
before passing only verified container paths to Cleanup.

For **pause, resume, move, takeover, or Chief-of-Staff migration**, follow lifecycle and
coordinator move.
