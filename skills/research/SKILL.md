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
  follow. Check the author's replies when the post points to a link. If Browse stays unavailable
  after its connection recovery, `https://api.fxtwitter.com/<user>/status/<id>` returns one post.
  It is a third party, so use it only for a post you know is public; report private posts,
  searches, and replies as unread.
- **YouTube:** read the captions, from the transcript panel through Browse or with the command
  below. Keep `--ignore-config`: without it, a `yt-dlp.conf` in the current folder can run commands.
  Give it one video at a time; a playlist or channel URL fetches every entry, so choose the videos
  first.

  ```bash
  uvx yt-dlp --ignore-config --no-playlist --skip-download --write-subs --write-auto-subs \
    --sub-langs "en,en-orig" -o "<scratch-dir>/%(id)s" -- "<video-url>"
  ```

- **Video in either:** look at frames when the answer depends on what is shown. Say when you
  worked from captions or frames without hearing the audio.

Return the canonical URL, date, timestamps, and how you read it, and name anything you could not
open. A child doing the reading also returns the source text or extracts it relied on. Inspect
them before using its result; a summary alone does not prove it read the source.

## Findings and acceptance

1. Follow factual claims to primary sources: official documentation, source
   code, specifications, datasets, or first-party APIs. Record the revision/date
   and limits of the evidence; distinguish findings from inference.
2. Write one Markdown note with a direct answer, claim-level citations,
   unresolved gaps, and implications for the requested decision.
3. Inspect the note and sources before accepting it. Finish when the question
   is answered with the required evidence, or report exactly what remains
   unsupported and what would resolve it. Return the note path and conclusion.
