# Standards review

Read the standards files supplied by the parent and any rules governing changed
paths. Check the supplied scope against documented standards and the Fowler
smells below (_Refactoring_, ch. 3), even when the repo documents nothing.
Skip anything tooling enforces. Documented repo standards always win. Suppress
a smell where the repo endorses the pattern.

- Mysterious Name — name obscures what something does or holds
- Duplicated Code — same logic shape across hunks or files
- Feature Envy — uses another object’s data more than its own
- Data Clumps — fields or parameters repeatedly travel together
- Primitive Obsession — primitive or string standing in for a missing domain type
- Repeated Switches — recurring switch or if cascade on the same type
- Shotgun Surgery — one logical change scattered across many files
- Divergent Change — one module edited for unrelated reasons
- Speculative Generality — flexibility for needs absent from the spec
- Message Chains — caller depends on a long navigation path
- Middle Man — mostly delegates
- Refused Bequest — ignores or overrides most inherited behavior

## Report

Return Standards separately from Spec in under 400 words. Distinguish hard
violations from judgement calls.

- Report every documented breach by file or hunk and cite the standards file
  and rule. These breaches can be hard violations.
- Name every smell found and quote the hunk. Always label smells as judgement
  calls (e.g. “possible Feature Envy”), never hard violations.

For each finding, include the code location, evidence, impact, and a concrete
remedy. Report coverage and gaps even when there are no findings. No findings
does not imply full coverage when gaps remain.

The parent owns triage, fixes, and further delegation and retains each finding’s
source.
