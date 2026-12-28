---
name: research
description: Use for X links or searches, YouTube links, or research that needs a written brief, delegation or continuity across sessions. Skip routine documentation, API and factual lookups.
---

# Research

Cite primary sources beside the claims they support. Give the answer, relevant
dates or versions, what you inferred and what you couldn't verify. When using
delegated findings, inspect the underlying evidence before accepting them.

## X and YouTube

Read the source yourself and continue the user's task. Include the canonical
URL, date, relevant timestamps and how you accessed it.

- **X:** Follow host access rules. For signed-in reading use
  [Browse](../browse/SKILL.md) read-only. Check the author's replies for links.
  If access still fails after recovery, `https://api.fxtwitter.com/<user>/status/<id>`
  can return one **known public** post. Never send private links to that third
  party. Report inaccessible searches, posts and replies as unread.
- **YouTube:** Read the transcript or fetch captions for one video. Keep
  `--ignore-config` because a local configuration can execute commands.

  ```bash
  uvx yt-dlp --ignore-config --no-playlist --skip-download --write-subs --write-auto-subs \
    --sub-langs "en,en-orig" -o "<scratch-dir>/%(id)s" -- "<video-url>"
  ```

- **Video on either platform:** inspect frames for visual claims. Disclose
  when you relied on captions or frames without hearing the audio.

## Research notes

Answer inline unless a note was requested, the investigation was delegated,
or another session needs the findings. For those cases keep one Markdown note
with the answer, cited evidence and open questions. Use session scratch or a unique
OS temporary directory outside the repo unless the user requested a destination
or the project requires maintained documentation. Keep the note accessible
until all dependent sessions finish.

For authorized delegation, pass the question and path together. The researcher
returns the source extracts they relied on. Include the absolute path with the answer,
in handoffs and in compaction summaries. Reopen and update it on resume.
