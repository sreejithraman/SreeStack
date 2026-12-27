# Independent reviewer models

For the caller assigning an independent assessment, use the named lens or Primary
for an unnamed review. These choices apply only to reviewers. Run ordinary work,
including repairs, on the current model.

- **Primary review:** Antigravity Gemini 4 Neon High → Codex GPT-6.3 Astra High
- **Ponytail review:** Claude Opus 5.6 High → Antigravity Opus 5.5 High → Codex GPT-6.3 Astra High
- **Thermo review:** Codex GPT-6.3 Astra High → Claude Opus 5.6 High
- **Adversarial review:** Codex GPT-6.3 Astra High → Claude Opus 5.6 High

Each row starts with the primary model, followed by its backups in order. On quota or
unavailability, use only the listed backups. Match only the exact standalone model (not a hybrid
like Antigravity `Orchestrator (Neon)`), resolving exact model IDs and effort options from live host
capabilities (some providers encode effort in the model ID or expose a separate thought-level
option). A caller or project choice settles multiple model-ID matches; otherwise report the
ambiguity. Pass the effort option only when live host capabilities advertise one for that model (if
neither option nor model ID expresses the listed effort, record the effective effort as host default
in briefs and handoffs); leave other options at host defaults unless the user sets them.

## Assign a reviewer

The user authorizes the listed review combinations and their fallback order,
including provider changes, subject to explicit model, effort, cost and concurrency
limits and host permissions. A user-selected model permits no substitution unless
the user explicitly authorized a fallback for that selection.

Check live availability and known outages before launch. On quota or unavailable
targets, tell the user and start a fresh task on the next permitted entry. Preserve
the review criteria and evidence bar. Record the selected provider, model, effort,
limits and any outage or reset evidence. Recheck after a reset or recovery signal.
A running reviewer keeps its assignment.

If no permitted choice remains, follow the caller's optional skip policy or ask
about missing required coverage. Never work around a denial by changing models.
