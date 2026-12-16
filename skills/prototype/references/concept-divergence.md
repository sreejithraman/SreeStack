# Concept divergence

Keep options in a plain baseline look through Pick so visual polish never biases a
choice about how the surface works.

## 1. Jobs

Write one sentence for who, when, and what outcome they need, followed by 4–6
**falsifiable jobs**—each something an interaction flow can visibly do or fail. A job
no model could fail is not a job. These become the top rows of the comparison matrix.

Stop for confirmation only when the jobs are genuinely ambiguous; otherwise state them
and continue straight through Ground, Diverge, and Compare.

## 2. Ground

Gather facts before anyone draws, and keep working notes in the calling workflow's
record or host scratch space:

- **Prior art:** inspect strong comparable products and platform conventions for the
  same job. Record **what to take** and **what to avoid** for every entry—an entry with
  nothing to avoid was not examined closely.
- **The real surface:** capture screenshots of every safely reachable existing screen or
  state in scope and list real values (dimensions, typography, copy, reachable states,
  errors). Look at the captures; reading view code alone is not looking. Apply the
  shared safety rules—never trigger real writes or external side effects to capture a
  state, and note unreachable states as gaps.
- **Hard facts:** list platform, permission, focus, layout, performance, and repo rules
  (`AGENTS.md`, ADRs) that constrain the surface, each with its source. Check open PRs
  or in-flight work touching the same surface so you do not design over active changes.
  State any fact that kills an option before drawing it.

## 3. Baseline reference frame

Draw **one** plain starting frame at real size (real system/project typography, colors,
and copy). When modifying an existing surface, match the current app and place it beside
the real screenshot; for a greenfield surface with no existing screen, draw one plain
starting shell using the target platform's or project's standard chrome and record its
specs in the pinned brief below. Every diverged option copies this baseline and changes
only what its interaction model intends, so options stay comparable as one product.

## 4. Pin the brief and diverge

Generate 3–5 **complete interaction models** (honoring any count the user specifies).
Each model is a **3-frame flow**—trigger, where it lands, and what remains on screen
after—and must answer every job. A single control tweak is a piece of a model, not a
model, and two options that differ only in styling are one model.

Write a short pinned brief before drawing so parallel drawers do not invent
conflicting content:

- **Scenario (fixed across every frame):** exact user input, realistic content, keys or
  gestures, timings, timestamps, and active context.
- **Rules and shared recipes:** platform/project UI rules and exact specs for shared
  chrome (shells, rows, buttons, bars) reused across models.
- **Model specs:** one-line summary (where the user looks, what they do, what lasts)
  and exact state for each of the 3 frames.

When fanning out in parallel through [Orchestration](../../orchestration/SKILL.md),
give each drawer the baseline frame, the shared brief, and only its own model spec,
copying the baseline whole, writing only its own files, and returning any missing brief
value as a question rather than inventing it.
Frames must speak for themselves—if a frame needs a caption, hint, or badge to make
sense, fix the design rather than labeling it. Present all models on one board—an HTML
sheet, [create-canvas](../../create-canvas/SKILL.md) workspace, or optional design
canvas—and label it as a storyboard, not proof of native feel: one row per model, its 3
frames, and a one-line **cost** underneath stating the real tradeoff (not marketing
prose). Put no "recommended" badge on the board; keep any recommendation in the
accompanying summary.

When drilling into one open detail during divergence, fix the **stress states** first
(short, long/crowded, empty, error, first run, right-after) and draw every variation
across all of them—a variation that only works in its best state loses in another column.

## 5. Compare independently and pick

Render the board and capture legible screenshots (overview plus per-row or frame-level
captures if a multi-row board shrinks text below readable size; inspect every capture
before sending). Have an independent read-only critic (a separate session via
Orchestration that did not draw the frames) score the models from those rendered board
images **plus** the Jobs, pinned scenario, Grounding hard facts, and relevant read-only
codebase/implementation evidence—with no author preference or recommendation—against the
jobs and fixed engineering/UX rows:

| Row | Question |
| --- | --- |
| **Jobs 1..N** | Top row is the primary job from step 1 |
| **First run** | Can a new user succeed without hand-holding? |
| **Speed / friction** | Does anything add steps, wait time, or perceived lag? |
| **Trust / privacy** | Are active states, permissions, and side effects unmistakable? |
| **Platform feel** | Does it fit the target platform's native conventions? |
| **Motion** | Do high-frequency actions stay crisp without gratuitous animation? |
| **Build cost** | Existing primitives vs new view types vs new platform/network machinery |

Rate every cell **Strong**, **Partial**, or **Weak** plus a few words of why—bare
ratings give the user nothing to disagree with. **Strong** always means better for the
user, including on cost rows (for example, Build cost: Strong uses existing primitives;
Weak requires new platform or network machinery). Label estimates explicitly and note
missing live proof beside the score; route decisive live-behavior questions to a Target
prototype before treating them as settled. Read each column top-down, not as a tally:
**Weak on Job 1 loses** regardless of lower rows. End with a recommendation naming one
model or a coherent hybrid (`<part>` from A, `<part>` from B), what it wins on, what it
serves worst, and what fact would change the recommendation.

If image rendering is unavailable, have the critic score from the available artifacts
and report the missing visual check as a gap; if independent delegation is unavailable,
score yourself and report the missing independence as a gap. Present the board and
matrix together via [Show Me](../../show-me/SKILL.md) and stop for the user's pick.

## Decision record

Before handoff, validate the picked model across the **stress states** (short,
long/crowded, empty, error, first run, right-after) if any state remains unproven. Record
the pick with:

- **Decided:** one sentence someone can design or build from.
- **Why:** the matrix rows it won on.
- **Why not:** the decisive losing row for every rejected model—one left out gets
  proposed again later.
- **Revisit when:** an observable trigger (metric, platform change, or user failure).
- **Still open:** remaining questions (for example, visual identity for a Look pass or
  live feel for a Target prototype).

Then settle the open-surface UI contract (when handing off) and handle board retention
or cleanup in Record and dispose.
