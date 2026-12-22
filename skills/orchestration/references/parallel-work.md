# Parallel work

Run one bounded job in parallel only when ready, independent assignments improve speed or
coverage. Before launching workers, read Orchestration's `SKILL.md` and follow its
delegation, assignment, and dispatch rules, including writer separation and the child
limit. Parallel work grants no authority to start a program, native goal, or recurring
schedule, publish a PR, or merge.

## Check independence

Separate files alone prove nothing. Each worker must be able to finish and be checked against
fixed inputs. No finding can change another worker's work before completion, and workers must
not contend for accounts, fixtures, ports, or devices.

Keep cohesive work with one owner and say so in the result. Start dependent work only after
accepting its inputs. For a measurable target across rounds, the caller runs the rounds and
selects the best result toward the target.

## Assign workers

- **Coverage** splits the job into required slices.
- **Race** gives workers the same outcome and separate outputs. Before launch, declare how to
  win (first valid pass, rank all, or best result).
- **Mixed** races approaches within slices, then assembles the required coverage.

If outputs must land together, name one child to integrate them. If you're a child, integrate
them yourself. Tell each worker which skills to use and require **PASS**, **ISSUES**, or
**BLOCKED** with evidence and gaps. Workers report every supported issue in scope and
distinguish what they exercised from hypotheses.

## Combine results

Reject results missing the revision or method named in the brief. Rerun that slice once.
After a second miss, record a gap. A gap never counts as a pass. Losing a required slice
leaves the job unmet.

Apply the declared rule. A winner must cover the whole brief. Once decided, cancel unneeded
workers. Reconcile live writers before reusing or replacing their outputs under
[recovery](reuse-and-recovery.md#recover-work).

Keep proven issues even when other workers pass. Agreement cannot prove an unobserved
outcome. Resolve conflicts against the artifact or return the open claim and the check that
would settle it.

Return one combined result only once every assignment has returned or you've reported it lost.
Include accepted outputs, one line per issue, each worker's disposition, evidence, gaps, the
race rule when used, and delivery work left for the caller.
