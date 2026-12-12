---
trigger: always_on
---

# LeoWorld Control Center — Workspace Governance Rules

These permanent workspace rules reinforce `AGENTS.md` and govern all agent activity in `LeoWorld-Control-Center`.

## 1. Project Authority
- Follow repository `AGENTS.md` and `docs/development/ENGINEERING_STANDARDS.md` at all times.
- Treat current repository product and architecture documentation (`docs/PRODUCT_CHARTER.md`, `docs/PRODUCT_REQUIREMENTS.md`, `docs/PRODUCT_ROADMAP.md`, `docs/SAFETY.md`, `docs/architecture/`, `docs/development/`) as the working baseline.
- The missing `v0.3.0_architecture_plan.md` and `universal_minecraft_roadmap.md` have not been supplied. Never invent their contents or claim to have read them.
- Do not implement future roadmap features (`v0.4`–`v1.0`) without explicit owner approval.

## 2. Architecture
- Respect the existing layered architecture under `src/leoworld_control_center/`:
  - `models/`: immutable domain models (`@dataclass(frozen=True)`, `StrEnum`) with zero Qt or I/O dependencies.
  - `core/`: business logic, allowlisted subprocess execution, and read-only parsers/services.
  - `ui/`: PySide6 presentation logic only. Keep business logic, subprocess calls, and file mutations out of UI components.
- Preserve the existing local-first architecture and current supported server scope.
- Do not introduce speculative multi-engine, multi-server, or remote-mutation capabilities.

## 3. Safety and Infrastructure
- Never read credential contents, tokens, passwords, private keys, or authentication files (including `offline-utils-auth.json`, `offline-utils.json`, Tailscale keys, or player passwords).
- Metadata-only existence and `lstat`/`stat` checks without following untrusted symlinks are permitted when necessary.
- Never modify real Minecraft server infrastructure during development or testing.
- Do not alter systemd services, `server.properties`, worlds, player data, backups, restore state, `firewalld` rules, Tailscale configuration, or backup timers.
- Use synthetic fixtures, mocks, and temporary test directories (`tmp_path`) exclusively in automated tests.

## 4. Git and User-Work Preservation
- Preserve all pre-existing modified and untracked files.
- Never perform destructive Git operations (`git reset`, `git clean`, `git checkout --`, `git restore`, `git stash`, `git rebase`, `git push --force`).
- Never stage, commit, push, merge, tag, release, or publish without explicit owner authorization.
- Never overwrite existing files without explicit approval.

## 5. Engineering Quality & Honesty
- Use safe subprocess execution via `AsyncCommandRunner` with explicit executable and argument allowlists (`shell=False`); never invoke `sudo`.
- Keep changes minimal, focused, and reviewable.
- Add regression tests for behavior changes.
- Respect accessibility (`setAccessibleName()`, `setAccessibleDescription()`, keyboard navigation), error handling, and clean shutdown/reliability.
- Report exact test commands and observed results; never fabricate metrics, compatibility, or unexecuted passes.
- Clearly distinguish verified facts from assumptions, limitations, and recommendations.
