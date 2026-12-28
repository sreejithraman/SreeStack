---
name: snip-snap
description: Use when asked to save for later, manage snips or lists, or work on a saved snip, or when you spot a speculative feature idea worth exploring later. Excludes project snip catch-up and unprompted saves of repo bugs, tech debt, or deferred review findings (use the repo's issue tracker).
---

# Snip Snap

Use `snipsnap --help` to discover commands. The CLI starts the app when needed.

Where `snipsnap` isn't installed, run the same commands through a connected tool
that runs it on another machine. Search your MCP tools for `snipsnap`, including
apps behind a gateway such as Executor. Without one, report that Snip Snap is
unavailable here and include any text you couldn't save.

## Save for later

Save text whenever the user asks (quick captures, rough or half-formed ideas,
reminders, snippets, personal todos). Write deferred actions as standalone todos.

**Snip Snap is not an issue tracker.** Never save concrete repo bugs, tech debt,
stale docs, missing tests, or deferred review findings to Snip Snap on your own;
those belong in the repo's issue tracker (or report them to the user when no
tracker is available or the repo is external).

**Agent-discovered ideas:** Save unprompted only when you spot a speculative
feature idea or promising direction worth exploring later that is outside the
current task, existing plans, open issues, and saved snips. Write it as a short
note naming the area, idea, and why it might be worth exploring, then continue
the current work.

## Complete saved work

When you take on a task from a saved snip, keep its ID so you can update that
same snip when you finish. Keep it Not Done while the work is underway.

`snips copy` normally marks the copied snip Done. When copying text to begin
work, pass `--mark-done off` so copying leaves the task open.

Once you complete the work and verify the result, mark the source snip Done
and confirm the update succeeded. If the work is partial or blocked, keep it
Not Done and explain what remains at handoff.

## Use the CLI

Use `--json` for results. Before changing saved data, read
[CLI writes](references/writes.md) for destinations, revisions, and retries.
Confirm the result before reporting success. If saving fails, preserve the
intended text and report it as unsaved at handoff.
