---
name: handoff
description: >-
  Produce a structured A-G engineering handoff report summarizing scope, repository state, file changes, verification evidence, risks, and exact next actions requiring owner approval.
---

# Structured Engineering Handoff

Use this skill at the end of a review or approved implementation task to prepare a clean report for independent review and owner acceptance.

## Constraints
- Never commit, stage, push, merge, tag, or advance automatically to another stage or milestone.
- Only cite file paths, symbols, behavior, and test results directly observed in this session.

## Required Report Structure
Produce the handoff using these exact sections:

- **A. Objective and scope** — Approved task, branch, and explicit out-of-scope boundaries.
- **B. Initial repository state** — Branch, HEAD commit, and pre-existing modified/untracked work preserved.
- **C. Files created or modified** — Exact list of files created/changed by this task (kept separate from pre-existing work).
- **D. Implementation summary** — Concise decisions, architecture alignment, and security/safety notes (or review summary if read-only).
- **E. Verification evidence** — Exact commands run, exit codes, observed outputs/counts, and environment limitations, explicitly reported as executed after the final edit (or explicitly marked not run for docs/governance-only tasks).
- **F. Remaining risks and limitations** — Unresolved defects, deferred items, headless-only gaps, or missing docs.
- **G. Exact next action requiring owner approval** — Clear decision prompt for reviewer/owner sign-off.
