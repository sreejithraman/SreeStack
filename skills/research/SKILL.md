---
name: research
description: Use when the user shares an X or YouTube link, or asks to research a question, search X, look up documentation or API facts, or gather background sources.
---

# Research

Own a question and the evidence needed to answer it. Resolve the decision and
scope. Use [General research](../orchestration/references/models.md#model-defaults)
for investigation and synthesis.

## Note storage

Choose the note path before delegating. Use the host-provided session scratch
directory outside the repo when available; otherwise create a unique directory
under a writable OS temp directory. Save in the project only when explicitly
requested or when the task requires maintained documentation, honoring its
destination.

Record the note's absolute path in task handoffs and compaction summaries.
Reuse and update the same note as findings change; reread it after compaction
or resume. Keep it available while the session or dependent workers need it.

When independent reading helps another owner continue useful work, use
[orchestration](../orchestration/SKILL.md) to delegate a bounded question with
that path. When dispatched as the researcher, own the investigation and synthesis;
assign additional children only when the brief permits it.

## X and YouTube links

Read these yourself; they need no other agent or model. When a link is context for another
task, read it and continue that task without writing a note.

- **X posts, replies, and search:** open them in the user's signed-in Chrome with
  [Browse](../browse/SKILL.md), because X refuses web fetches. Only read: never post, like, or
  follow. Check the author's replies when the post points to a link. If Browse is unavailable,
  `https://api.fxtwitter.com/<user>/status/<id>` returns one post's text and media URLs.
- **YouTube:** read the captions (`uvx yt-dlp`, or the transcript panel through Browse).
- **Video in either:** look at frames when the answer depends on what is shown. Say when you
  worked from captions or frames without hearing the audio.

Return the canonical URL, date, and timestamps for what you use, and name anything you could not
open. When a child did the reading, inspect its evidence; its summary alone does not prove it.

## Findings and acceptance

1. Follow factual claims to primary sources: official documentation, source
   code, specifications, datasets, or first-party APIs. Record the revision/date
   and limits of the evidence; distinguish findings from inference.
2. Write one Markdown note with a direct answer, claim-level citations,
   unresolved gaps, and implications for the requested decision.
3. Inspect the note and sources before accepting it. Finish when the question
   is answered with the required evidence, or report exactly what remains
   unsupported and what would resolve it. Return the note path and conclusion.
