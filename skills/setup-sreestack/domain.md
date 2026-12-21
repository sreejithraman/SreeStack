# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

Preserve the project's configured paths. Otherwise use existing `GLOSSARY.md` /
`GLOSSARY-MAP.md`, or legacy `CONTEXT.md` / `CONTEXT-MAP.md` when they hold the
domain vocabulary. Follow the map's links to the relevant context. Resolve any
competing authoritative files before writing; keep one glossary per context.
The names below are defaults for new layouts. An explicitly requested migration
through `setup-sreestack` renames legacy glossary files and updates these
configured paths and their consumers together.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root, or
- **`GLOSSARY-MAP.md`** at the repo root if it exists: it points at one `GLOSSARY.md` per context. Read each one relevant to the topic.
- **`docs/adr/`**: read ADRs that touch the area you're about to work in. In multi-context repos, also check `src/<context>/docs/adr/` for context-scoped decisions.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `domain-modeling` skill (also used by `grill-with-docs` and, when project documentation edits are in scope, `improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

## File structure

Single-context repo (most repos):

```
/
├── GLOSSARY.md
├── docs/adr/
│   ├── 0001-event-sourced-orders.md
│   └── 0002-postgres-for-write-model.md
└── src/
```

Multi-context repo (presence of `GLOSSARY-MAP.md` at the root):

```
/
├── GLOSSARY-MAP.md
├── docs/adr/                          ← system-wide decisions
└── src/
    ├── ordering/
    │   ├── GLOSSARY.md
    │   └── docs/adr/                  ← context-specific decisions
    └── billing/
        ├── GLOSSARY.md
        └── docs/adr/
```

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in `GLOSSARY.md`. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

The code stays the source of truth for what the app does; ADRs record why. If the code has already moved on from an ADR, trust the code and note the stale ADR for `/domain-modeling` to replace or delete. If your proposed change contradicts an active ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_
