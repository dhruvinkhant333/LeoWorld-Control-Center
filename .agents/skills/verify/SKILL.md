---
name: verify
description: >-
  Execute approved project test and static verification commands after edits and report exact commands, exit codes, test counts, failures, and limitations honestly.
---

# Project Verification

Use this skill after code or test edits (or when explicitly asked to verify repository health) to run approved local checks and report observed results.

## Constraints
- Never claim a check passed unless its command was actually executed after the final edit and its output was directly observed.
- Never run tests that touch live systemd units, Tailscale/firewalld configuration, world directories, or real authentication files.

## Steps
1. Run the standard LeoWorld Control Center verification suite:
   ```bash
   QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
   .venv/bin/python -m compileall -q src tests
   git diff --check
   ```
   *(If a narrower or alternative command is used, state the exact command run and why.)*
2. Record exact exit codes, pass/fail/skip counts, and timing from tool output.
3. If any check fails or errors, report the exact failure honestly and do not mark verification as passed.
4. State known test limitations clearly (such as `QT_QPA_PLATFORM=offscreen` headless rendering, mocked subprocesses, or unexercised live KDE Plasma / host systemd behavior).
