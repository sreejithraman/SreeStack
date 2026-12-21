---
name: shape
description: Use when asked to work through a rough idea together toward a brief or multi-outcome spec. Excludes direct implementation and synthesis of settled decisions.
---

# Shape

Turn a rough idea into ready work through conversation and evidence. Start from
the user's idea and the sources they point to. Leave one settled brief, or one
spec when the idea holds several outcomes, in a record the user can open. You
are done when every decision that changes the outcome is settled, except one
recorded as the question Try will answer, and the brief or spec is usable, or
the user drops the idea and the record says why.

Shaping authorizes one brief or spec and no production work. Linked skills own
their procedure and return to you; you own the record and the stop. Only an
explicit build request authorizes a production handoff to
[Implement](../implement/SKILL.md) or [Coordinator](../coordinator/SKILL.md).

## The record

Keep one record for the whole shaping. Reuse an existing spec or task record you
are authorized to write. Otherwise keep a task-owned Markdown draft outside the
repo, in the host's scratch space, and link its absolute path in the thread. Move
it to project docs or the tracker only when the user asks. Keep drafts out of
the glossary and ADRs.

Use [Reframe](../reframe/SKILL.md)'s brief contract for each outcome. Add
Draft, Settled or Dropped status, links to sources, research, prototypes and
captures, and each open question with what it blocks. Record the requested
finish line or mark the proposed one with its reason. Name any question
reserved for Try.

Write each decision directly into the field it changes and show the updated
record. Keep only rejections whose reasons matter later. Skip transcripts and
separate decision logs.

## 1. Ground and frame

Read the idea, the sources it names, and the code and records it touches. When
the outcome, proof, and scope are already clear, say so. A clear single outcome
needs no record: route the request as its brief under stage 5. Clear work with
several outcomes opens the record and goes to stage 4 for its spec. Otherwise
form the first brief with Reframe and open the record as Draft.

Done when the desired change, its sources, and the next uncertainty are explicit,
and the record's path is in the thread. For a clear single outcome, done when
Implement has the request or the user has the offer.

## 2. Resolve what matters

Take the open question that would change the outcome most, and route it:

| The question needs | Use |
| --- | --- |
| A choice only the user can make | [Grilling](../grilling/SKILL.md) |
| A fact | Look it up, or [Research](../research/SKILL.md) for a cited answer |
| Seeing it, including a feel such as "less cluttered" | Stage 3 below, before abstract preference questions |
| Agreed terms, or a decision worth an ADR | [Domain Modeling](../domain-modeling/SKILL.md) (record proposed terms or ADRs in the shaping record; write project docs only when asked) |
| A consequential interface or ownership design | [Architect](../architect/SKILL.md), design only |

Specialists are optional; use one only when its question is open. Write each
answer into the record. When the outcome or its proof changes, run Reframe again
on what changed. Keep doing safe, reversible discovery while a question waits.

Done when no open decision would change the outcome, or each one left names
exactly what it waits on.

## 3. Try a direction when seeing helps

Have [Prototype](../prototype/SKILL.md) use the record for its verdict and
[Show Me](../show-me/SKILL.md) present the options. Resume shaping after the
choice. Trying an option grants no permission to ship.

Done when the user can open each option, the evidence tells them apart, and the
verdict and the prototype's disposition are in the record.

## 4. Settle ready work

Check each outcome against Reframe and Implement's finish-line policy
(`Land`, `Try`, or `PR`). If only trying the build can answer a question,
record it and propose Try. The execution owner states the finish line at
startup. Settlement alone never authorizes Land.

For several outcomes, turn the same record into one spec with
[To Spec](../to-spec/SKILL.md). The coordinator splits it into tasks.

Mark the record Settled without a separate approval. Showing the settled
record with the offer or handoff in stage 5 is the user's chance to correct it;
a correction reopens the record as Draft.

When the user drops the idea, mark the record Dropped with the reason and what
was learned. When something outside the conversation blocks settling, leave the
record as Draft with the exact gap and what it blocks.

Done when the record is Settled and each outcome meets the record contract, with no
open choice that would change one other than a recorded Try question.

## 5. Show and route

Show the record with Show Me; with no record, restate the request as a brief in
the thread. When the user already asked to build, hand that record or brief to
Implement for one outcome or to Coordinator for a spec, without asking again.
Otherwise offer that step. Publish to a tracker only when the user asks.

After a handoff, the execution owner carries the conversation, including a Try
result. Keep the record or brief as its input; don't restart shaping or copy it.

Done when the user can open the record or brief, and the next owner has it or
the user has seen the offer.
