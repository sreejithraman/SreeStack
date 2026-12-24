---
name: cleanup
description: Use when asked to clean up finished or abandoned work or run housekeeping on worktrees, branches, DerivedData, task folders, dev apps, servers, or simulators/emulators. Excludes active work and needed stack layers.
---

# Cleanup

Remove verified, disposable resources left behind by merged, explicitly rejected or abandoned work, and run
safe housekeeping across git state and local development resources. Start from a merge handoff,
an explicit abandonment/cleanup request, or a housekeeping scope. You are done when every in-scope
eligible resource is verified removed or stopped, the local default branch is refreshed (or its
skip reason recorded) when a repository is in scope, and the report lists removals, bytes freed
when measured, retained or skipped targets with reasons, and recovery details (recorded branch
heads or reflogs).

## Guardrails

- **Proven ownership and disposal reason only:** age or a stale-looking name never makes a
  resource disposable. Preserve user changes, ignored user data, retained app data, shared caches,
  unrelated work, explicit retention requests, and resources needed by an unmerged stack layer or
  active task.
- **Explicit paths only:** resolve deletion paths to concrete locations; reject roots, home
  folders, workspace roots, unresolved variables, globs, symlinks, and shared paths without
  proven ownership. Ask before removing retained user data, shared caches, release artifacts,
  or uncertain resources.
- **Scope:** an explicit cleanup request or an authorized merge handoff covers verified task-owned
  temporary resources (worktrees, branches, dev processes, simulator/emulator installs, temporary
  devices, disposable test data, and explicitly scoped disposable task directories). It never
  authorizes unrelated or uncertain targets.

## 1. Inventory

Inventory applicable candidate resources: explicitly scoped task directories, review surfaces,
development apps and servers/watchers, simulator/emulator devices and installs, slot claims,
runtime/state files, build folders, and Xcode DerivedData. For Mac apps, processes,
simulators/emulators, or Xcode DerivedData, read
[development resources](references/development-resources.md#identify-resources).

When the goal is disk space, start with the candidates whose removal frees the most. If `coroner` is
installed, read `coroner --help`, scan the candidates together with every folder whose repositories
could borrow from them, and rank by `frees_bytes.at_least`. Otherwise use `du` for leads and make the
checks below by hand; it counts APFS clones in full, so only `df` shows what a removal freed. Coroner's
output is evidence for those checks, never a verdict:

- `null` means unknown. Settle it another way, or keep the folder.
- Treat a folder with entries in `lends_to` as a borrowed repository, and one with `tracked_files`
  above zero as holding source. Zero does not rule out logs, captures or other evidence, so list the
  folder's contents.
- An empty `in_use_by` does not show that a task has finished. Check the PR and every host thread
  that uses the worktree, including one coordinating work elsewhere.
- Repeat the same scan right before removal, then compare the estimate with `df`.

Inspect candidate directories for checkouts, `.git` files and bare repositories.
If a candidate sits inside a worktree, inspect staged, unstaged, and untracked files under its path
to separate user changes and uncertain files from disposable output.
For an explicitly scoped task directory, inspect its contents, ownership, retained or ignored
user data, nested checkouts, and active consumers before treating the directory as disposable.

**Before judging eligibility, read and follow [Git resources](references/git-resources.md)**
if the scope includes a repository, branch, ref or worktree, if inspection reveals a checkout,
a `.git` file or a bare repository, or if disposal relies on a PR or commit having landed.
Discovery, including of an enclosing repository, does not expand the authorized scope.

Prefer project cleanup or slot-release commands over hand-written deletion (inspect their effects
and arguments first; use them only when scoped to verified targets). Record each candidate's exact
target, owner, current tip if it is a ref, and disposal evidence. Ask for clarification only when
ownership or scope is ambiguous; assess multiple clear candidates separately.

## 2. Check eligibility

Verify completion separately for each branch, folder or task. A recorded decision to reject
or abandon a particular experiment can establish completion without a merge. A closed PR,
inactivity or choosing another design alone cannot. Keep unique work unless the user explicitly
authorized discarding those changes or you verified a saved copy under the rule below.
Within authorized cleanup, proceed without asking again for inactive, task-owned resources
that pass these checks, including worktrees whose local changes pass the Git copy check.

Before calling something the only copy, check where the project stores it (its remote, releases, or
content bucket). If you did not check, say so.

- **Git repositories being removed** (clones, and package clones in build folders): a checkout you are
  keeping can borrow their objects, and removal breaks it. Search the other known checkouts and their
  build folders for `objects/info/alternates` files, and resolve each entry to its real path (relative
  entries start at that `objects` folder). Keep a repository while a checkout outside the removal set
  borrows from it, and report which folders you searched.
- **Saved copies:** when the user asks to clear work that holds unique changes without saying to discard
  them, save only what no command, remote, or project store can bring back, and verify each copy before
  removing its source. Never commit secrets.
  - Bundles and irreplaceable ignored files: one dated folder outside every target and temporary folder.
  - List the build output, logs, and downloads you leave out, and propose a date to delete the copies.

## 3. Clean eligible resources

- **Review surfaces, dev processes, Mac apps, simulators/emulators, and Xcode DerivedData:**
  stop only matching review surfaces (following [Show Me](../show-me/SKILL.md) when available)
  and task-owned processes, and follow
  [development resource cleanup](references/development-resources.md#clean-up).
- **Build folders and explicitly scoped task directories:** measure and remove exact task-owned
  build folders or proven-disposable task directories while keeping retained app data and ignored
  user data. Remove a shared build cache only after user approval, when no build is active and no
  other worktree can use it.

For Git targets, follow the removal and default-branch procedures in Git resources.

## 4. Verify and report

Confirm stopped processes have exited, kept devices have the expected power/install state, deleted
temporary devices are absent from inventory, and removed folders or resources are absent on disk.
When a repository is in scope, recheck changed refs, affected worktrees, and the local default
branch against its upstream. Report the outcomes required above and state partial cleanup plainly.

For each item kept or saved, say what it is, whether another copy exists, and whether you recommend
keeping or deleting it.
