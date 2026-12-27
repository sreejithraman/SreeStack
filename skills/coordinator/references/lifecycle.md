# Heartbeat, pause, resume, and migration

Read this when setting up or tuning a program's heartbeat, pausing or resuming a program, or
migrating an older Chief-of-Staff program.

## Heartbeat

In an ensemble only Operations runs this section. Set up one heartbeat at program start as a liveness backup (owner messages and PR watches act
sooner). Choose a finite next-check interval from owner reports, next expected event, deadlines,
and acceptable delay if an event is missed. Honor user cadence/limits; keep 10 minutes when active
owners are running and timing is unknown, and record a timing reason in `next` whenever lengthening
unchanged waits.

- **Ensemble delivery pending:** keep Operations ticking until the pinned thread
  receives the update, including when a decision is the only remaining wait.
- **0 running owners, waiting purely on the user:** pause the heartbeat (`enabled: false`) so idle
  ticks do not burn turns — the user's reply resumes you immediately. `record.py status`
  prints a `hint:` whenever its verdict is `waiting`. On the first ordinary wake or Inbox answer
  that restores running owners or external waits (`start` and `status` print a resume cue when
  running owners move from 0 to >0), explicitly re-enable the paused heartbeat (`enabled: true`)
  and verify `enabled` and `nextRunAt`.
- **0 running owners, waiting only on slow external events** (upstream issue, teammate review):
  lengthen to 1–6 hours with the reason in `next`.
- **Large thread or read timeout:** keep the same thread. Recover context from the
  committed record and targeted reads. A size warning never authorizes a move.

In T3, call `schedule_task` with an interval trigger, `bindToCurrentThread: true`, and this exact
prompt verbatim — never stuff holds, grants, or model notes into it (`program.json` holds those):

```text
Coordinator heartbeat for <program title>. Run
python3 <this skill's absolute folder>/scripts/record.py status --heartbeat --chief-id <this thread ID> --state <absolute path>/program.json
and follow its first line. On `heartbeat: quiet`, skip `SKILL.md` and end immediately with a one-line acknowledgement (never an empty turn). On `heartbeat: not-chief`, delete this stale heartbeat task and end with a one-line note without touching the record. On `heartbeat: wake` or `heartbeat: done`, check `chief` in `HEAD:program.json`, re-read <this skill's absolute folder>/SKILL.md, act on what `status` lists, and update the heartbeat under <this skill's absolute folder>/references/lifecycle.md only when the cadence should change or the prompt needs upgrading.
```

Record the timing policy and task ID with `record.py grant --heartbeat "<policy and task ID>"`.
Before ending any working or waiting turn, replace `next` with one short line (at most 280
characters): the next action, interval/reason if changed, and sooner-wake event — never a history
log. Update the existing task by `scheduledTaskId`
(`schedule: {type: "interval", everyMs: <ms>}`) only when the interval changes or to upgrade an
older heartbeat prompt to the template above; verify returned
`enabled` and `nextRunAt` and report any failure instead of claiming liveness. (Every tick invokes
the model; `status --heartbeat` prints `quiet` so you skip `SKILL.md` and end with a one-line ack,
not zero model calls.)

If the host has no scheduled tasks, record that in `grant.heartbeat`, and wait on outstanding owner
runs through the host before ending a turn.

## Pause

Bring the record current and pause the heartbeat (`schedule_task` with `enabled: false` in T3).

## Resume

1. Check `chief` in `HEAD:program.json`. Send a resume request to that thread.
   A resume does not transfer ownership. Follow `coordinator-move.md` only for
   an explicitly authorized transfer.
2. Re-read `SKILL.md`, start from `next`, and run `record.py status`.
3. Reconcile the record with current files, threads, and forge state, and verify private sync
   under `hosting.md` before dispatching new work.
4. Re-enable the paused heartbeat — or recreate it if deleted/missing, updating `grant.heartbeat` —
   and verify `enabled` and `nextRunAt` (upgrade any older heartbeat prompt to the template above).

## Chief-of-Staff migration

For a program created under the older Chief of Staff skill: follow Resume above. For a missing or prose
`chief`, get explicit authorization to repair ownership under `coordinator-move.md`. Then run
`record.py status` from this skill's folder, record the grant (`record.py grant`) from what the
user already authorized (citing those sources; the resuming message authorizes the heartbeat), set
up the heartbeat, and sync the program so it shows the Inbox.
