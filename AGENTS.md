# SreeStack

This repo is the source of truth for user skills. Edit them here, not in live
skill folders. Built-in and plugin-managed skills stay with their hosts.

- Design each skill as one coherent tool for its current task. On every revision,
  especially a large one, reconsider its structure as if writing it from scratch.
  Preserve useful behavior and important details, not inherited file layouts or
  wording. Merge overlap and resolve conflicting guidance.
- Assign every skill one layer (`foundation`, `capability`, or `workflow`) in
  `scripts/skill_layers.json` and keep cross-skill dependencies downward-only.
  `scripts/check_skills.py` enforces cross-layer links mechanically (only exact
  entry-boundary routing pointers may be allowlisted as upward links); ordering
  between lower and higher workflows stays a review check.
- Organize references by the task, concept, or interaction they teach. Link them
  from `SKILL.md` where an agent needs them. Source authors and upstream skill
  boundaries must not shape the skill's instructions or reference groups.
- Keep origins, import history, and source mappings in `SOURCES.md`; put credits
  in `README.md` and required license notices in the repo's notice files. Skill
  instructions should stand on their own without origin notes. Keep technical
  citations beside guidance when they support an API or behavior claim.
- Keep `skills/` flat. Put each skill’s supporting files inside its folder.
- Use current local skill names in source records. Preserve upstream names and
  paths that identify imported sources.
- Before modifying a skill, read its entry in `SOURCES.md` for its import baseline
  and local differences, including invocation choices. Before cutting imported
  text, read the upstream original at that baseline and keep what it was for.
- Upstream updates must preserve local adaptations and invocation choices
  unless the user asks to change them. The recorded revision is the import
  baseline, not the latest version checked.
- Update `SOURCES.md` when an origin, import baseline, or local difference changes.
  Describe the current difference, not how the skill was built. Keep local-only
  skills to a short origin note. Git holds edit, rename, and review history.
- Run repository checks with `python3 scripts/check.py`, and one script or test
  with `python3 scripts/check.py scripts/test_sync_hosts.py`. Install no packages
  for them.
- Keep skill instructions, setup, and supporting references inside each skill's
  folder. Use [README.md](README.md) for the repository overview, skill discovery,
  and links.
