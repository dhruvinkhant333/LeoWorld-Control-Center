---
name: stage-review
description: >-
  Review a named milestone or stage read-only against approved scope, architecture, security, accessibility, reliability, and tests, producing prioritized findings with evidence.
---

# Independent Stage Review

Use this skill when asked to audit or review a specific milestone stage without implementing fixes.

## Constraints
- **Read-only:** Never implement fixes or modify files automatically during a review.
- Never read authentication secrets, tokens, or credential files, and never modify real host infrastructure during review or test execution.
- Do not invent contents of missing architecture or roadmap documents.

## Steps
1. Run the `preflight` checks to establish branch, HEAD, and existing uncommitted work.
2. Read the approved scope and invariants for the named stage in `docs/PRODUCT_REQUIREMENTS.md`, `docs/PRODUCT_ROADMAP.md`, `docs/architecture/SECURITY_MODEL.md`, `docs/development/ENGINEERING_STANDARDS.md`, and `docs/reports/`.
3. Inspect the stage's `models/`, `core/`, `ui/`, and `tests/` files directly, checking:
   - Scope completeness and edge cases.
   - Layer separation (`models/` → `core/` → `ui/`).
   - Security invariants (secret redaction, metadata-only auth checks, symlink/path safety, allowlisted `shell=False` commands, no host mutations).
   - Concurrency and lifecycle safety (timers, cooldowns, async workers, `closeEvent` cleanup).
   - UI accessibility (`setAccessibleName()`, `setAccessibleDescription()`, keyboard focus/shortcuts).
   - Missing or shallow regression tests.
4. Run relevant safe read-only verification commands when appropriate (e.g., `QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v`).
5. Present an overall verdict (`PASS` / `PASS WITH FINDINGS` / `FAIL`) and prioritized findings with exact file paths, line references, and observed evidence. Explicitly separate **confirmed defects** from **potential concerns / assumptions** and list test limitations.
6. Stop after reporting findings and wait for owner review before making any code changes.
