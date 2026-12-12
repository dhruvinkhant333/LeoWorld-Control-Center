---
name: safe-implement
description: >-
  Implement an explicitly owner-approved task scope with minimal, reviewable changes while preserving unrelated modifications, untracked work, and host infrastructure.
---

# Safe Scoped Implementation

Use this skill only after the owner has explicitly approved a concrete task scope and acceptance criteria.

## Preconditions
- Verify there is an explicit owner-approved scope. If the scope is unapproved or ambiguous, stop and ask before editing.

## Constraints
- Preserve all unrelated modified and untracked files.
- Never stage, commit, push, merge, tag, or run destructive Git commands (`reset`, `clean`, `checkout --`, `restore`, `stash`, `rebase`, `push --force`).
- Never modify real Minecraft infrastructure (systemd units, `server.properties`, worlds, player JSONs, backups, firewall rules, Tailscale, or timers).
- Never read authentication secrets, use `sudo`, or use `shell=True`.
- Stop immediately if implementation would require host infrastructure changes or exceed the approved scope.

## Steps
1. Run `preflight` (or verify `git status --short`) to record existing work that must remain untouched.
2. Inspect only the files relevant to the approved scope.
3. Make minimal, focused, reviewable changes following `models/` → `core/` → `ui/` separation and `docs/development/ENGINEERING_STANDARDS.md`.
4. Add or update regression tests using synthetic fixtures, mocks, and `tmp_path` directories.
5. Inspect `git status --short`, `git diff` on edited files, and any newly created files to confirm zero unintended changes, zero host-specific identifiers, and clean formatting.
6. Run the `verify` skill checks after the final edit, then prepare a `handoff` report.
