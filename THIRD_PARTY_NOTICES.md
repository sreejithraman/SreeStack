# Third-party notices

This file maps bundled material to upstream license notices. See
[SOURCES.md](SOURCES.md) for exact import revisions, paths, and local changes.
SreeStack’s original work uses the root [MIT License](LICENSE). Imported
material keeps the terms listed below; the root license does not replace them.

| Source | Bundled material | Notice |
| --- | --- | --- |
| Block / Matt McKenna | mac-work dependency lifecycle patch | [Apache-2.0](skills/mac-work/licenses/agent-task-queue.txt); [modifications](skills/mac-work/NOTICE.md) |
| Savi Singh / minor-inventions Morse | prototype concept-divergence reference and ui-design art-direction reference additions | [MIT](licenses/minor-inventions-morse.txt) |
| David Collado / Koubou | koubou screenshot design workflow and references | [MIT](licenses/bitomule-koubou.txt) |
| Julien Thibeaut / ibelick skills | extract-taste skill, measuring script, and canvas; create-canvas skill | [MIT](licenses/ibelick-skills.txt) |
| Benji Taylor / Stageshow | stageshow skill, React kit, examples, playground, and scripts | [MIT](licenses/benjitaylor-stageshow.txt); [asset notices and terms](skills/stageshow/NOTICE.md) |
| OpenClaw Foundation | 1password CLI authentication and secret-handling adaptation | [MIT](licenses/openclaw.txt) |
| Sree Raman / Snip Snap | snip-snap | [MIT](licenses/sreejithraman-snip-snap.txt) |
| Rudrank Riyam | app-store-connect usage and workflow guides | [MIT](licenses/rudrankriyam-app-store-connect-cli-skills.txt) |
| HumanLayer / Dex Horthy | PR visual guidance credited by Matt Pocock | [MIT](licenses/humanlayer-skills.txt) |
| Matt Pocock | Skills and Standards/Spec review references listed in SOURCES.md | [MIT](licenses/mattpocock-skills.txt) |
| Nico Bailon / skill-diet | writing-for-agents revision, tool-guidance, and evaluation procedures, including its comparison rules | [MIT](licenses/nicobailon-skill-diet.txt) |
| Jay E / RoboNuggets; technique credited to Matt Shumer | gauntlet-loop adaptation; changes recorded in SOURCES.md | [CC BY 4.0](licenses/robonuggets-gauntlet-loop.txt) ([upstream](https://github.com/robonuggets/gauntlet-loop/tree/9b1975a1b8f01981f3f1e6b667ad3aaf907178ea)) |
| Emil Kowalski | animate; motion and gesture behavior; typography and materials; interface access/input and review guidance | [animate MIT](licenses/emilkowalski-animate.txt), [design engineering MIT](licenses/emilkowalski-design-eng.txt) |
| Jakub Antalík / transitions.dev | animate pattern references and tuning guidance | Unresolved: no license file found at the recorded revision |
| Dietrich Gebert / Ponytail | review/references/ponytail.md and engineering-principles simplicity ladder | [MIT](licenses/DietrichGebert-ponytail.txt) |
| Cursor | review/references/thermo.md | [MIT](licenses/cursor-plugins.txt) |
| OpenAI | review/references/adversarial.md (adapted) and adversarial-output.schema.json (unmodified) | [Apache-2.0](licenses/openai-codex-plugin-cc.txt), [NOTICE](licenses/openai-codex-plugin-cc-NOTICE.txt) |
| Gemini CLI Extensions | review/references/gemini.md (adapted) | [Apache-2.0](licenses/gemini-cli-extensions-code-review.txt) |
| Lauren Tan / pstack | arena, architect, how, show-dont-tell, correct, engineering-principles, verify, blast-radius, why, codebase-design, diagnosing-bugs, pr, handoff, coordinator, swarm, and orchestration adaptations | [MIT](licenses/lauren-tan-pstack.txt) |
| Anthropic skills | ui-design art-direction guidance | [Apache-2.0](licenses/anthropics-frontend-design.txt) ([upstream](https://github.com/anthropics/skills/blob/34040c9c568585f6929bedeaad110ad08f079624/skills/frontend-design/LICENSE.txt)) |
| Anthropic Claude Plugins Community | eli5 (adapted) | [Apache-2.0](licenses/anthropics-claude-plugins-community.txt) |
| GitHub gh-stack | gh-stack | [MIT](licenses/github-gh-stack.txt) |
| Szymon Chmal / Callstack SimLock | simulator-lifecycle skill entrypoint | [MIT](licenses/callstackincubator-simlock.txt) |
| s0xDk / s13k | ui-design skill, web references, and token asset | [MIT and scope note](licenses/s0xdk-refactoring-ui-skill.txt) |
| Vojta Holik / good-css | ui-design CSS and browser references; animate CSS pattern variants | [MIT](licenses/vojtaholik-good-css.txt) |
| Million Software | react-doctor | [Modified MIT](licenses/millionco-react-doctor.txt) |
| Vercel Labs | react-best-practices | Unresolved: upstream repo README and skill frontmatter claim MIT; no license file found at the recorded revision |

Copies of Stageshow's kit or examples must include its MIT notice and retain
applicable asset notices and terms listed in `skills/stageshow/NOTICE.md`.
Copies of extract-taste's `canvas/` files must include the ibelick skills MIT notice.

HumanLayer’s notice was checked on 2026-10-03 at the revision in `SOURCES.md`.
Good CSS's notice was checked on 2026-10-08 at its recorded import revision.
Gauntlet Loop's notice was checked on 2026-10-12 at its recorded import revision.
Skill Diet's notice was checked on 2026-10-29 at its recorded import revision.
ibelick skills' notice was checked on 2026-12-06 at its recorded import revision.
Morse's notice was checked on 2026-12-16 at its recorded import revision.

The files in `licenses/` copy upstream license files at the revisions in
SOURCES.md. Koubou was checked on 2026-10-02; OpenClaw was checked on 2026-09-29;
Anthropic skills was checked on 2026-09-12; App Store Connect
was checked on 2026-09-08; Vercel Labs react-best-practices was checked on
2026-09-18; the other notices were checked on 2026-09-06. Cursor’s notice comes from
`cursor-team-kit/LICENSE`. Existing per-skill notices remain in place.

React Doctor’s notice includes restrictions on model training and certain paid
products or services. Do not describe it as plain MIT. Its terms still apply alongside
the root license.

The original parent-skill import baseline for animate remains unknown; its
reference imports have recorded revisions in SOURCES.md. The redistributed
design engineering guidance is tied there to commit `d23d7f88a2e21c9e4b1418c7abe420f5c1052ba7`,
while its earlier local import baseline remains unknown. The imported revision
for s0xDk/refactoring-ui-skill also remains unknown. Bundled notices do not resolve
those source-history gaps.
Linked API docs, component catalogs, and other live references sit beside the
guidance they support; links alone are not bundled copies.

The Coordinator command center loads Lucide `1.67.0` as an external,
integrity-checked browser dependency. Its assets are not bundled in this repo.
See the [upstream ISC and Feather MIT license](https://cdn.jsdelivr.net/npm/lucide@1.67.0/LICENSE).
