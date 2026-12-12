---
name: preflight
description: >-
  Inspect Git branch, HEAD, status, project rules, existing uncommitted work, and target-file conflicts before starting any task without modifying files.
---

# Preflight Inspection

Use this skill before beginning any review, planning, or implementation task to establish a safe preservation baseline.

## Constraints
- **Read-only:** Never modify, stage, delete, rename, or overwrite any file during preflight.
- Never run destructive or mutating Git commands (`reset`, `clean`, `checkout --`, `restore`, `stash`, `rebase`, `push`, `commit`, `add`).

## Steps
1. Read `AGENTS.md` and `.agents/rules/leoworld-governance.md` (plus any task-relevant docs under `docs/`).
2. Inspect current repository state:
   ```bash
   git branch --show-current
   git rev-parse --short HEAD
   git status --short
   ```
3. Inspect `.agents/` contents if present.
4. Inventory all pre-existing modified tracked files and untracked files so they are preserved throughout the session.
5. If target files are planned for creation, check whether any target path already exists; if a conflict exists, stop and report it instead of overwriting.
6. Verify whether required specification or plan documents exist; explicitly report missing documents rather than inferring their contents.
7. Record a concise preflight snapshot containing:
   - Current branch
   - Current HEAD commit
   - Modified tracked files
   - Untracked files
   - Existing target-file conflicts
   - Missing architecture or specification documents
