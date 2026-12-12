# Git Workflow & Release Governance

---

## 1. Branching Model

- **`main` *(Target Stable Branch)*:** Protected primary integration branch once public GitHub workflow is active.
- **Feature & Fix Branches:** Focused branches per milestone or defect (`feature/v0.3-secure-remote-platform`, `fix/<issue>`, `docs/<topic>`).
- **No History Rewriting on Shared Branches:** Never run `reset --hard`, `clean -fd`, `rebase`, or `push --force` without explicit owner authorization.

## 2. Pull Request & Review Gate

1. Rebase/merge clean local work onto focused branch (preserving linear or clean PR merge commits).
2. Pass GitHub Actions CI checks (`tests.yml`, `lint.yml`, `build.yml`).
3. Pass security and public-hygiene review (verify no secrets, host paths, private IPs, or `shell=True`).
4. Require explicit owner acceptance before merging or tagging a release.

## 3. Commit Conventions

Use clear, scoped messages describing *what* changed and *why*:
- `feat(network): add read-only Tailscale Serve TCP posture assessment`
- `fix(backup-verify): classify destination symlinks and regular files safely`
- `docs(architecture): document adapter capability contracts`
- `test(notifications): verify monotonic cooldowns and tray-unavailable fallback`

## 4. Release & Licensing Policy

- Releases are milestone-driven (`v0.3`, `v0.4`, …) with synchronized [`CHANGELOG.md`](../../CHANGELOG.md), `pyproject.toml`, `__init__.py`, and AppStream metadata updates approved explicitly by the owner.
- **License Governance:** Current release (`v0.3.0+`) is licensed under the MIT License ([`LICENSE`](../../LICENSE), Copyright (c) 2026 LeoWorld); earlier public snapshots (`0d5db21`–`822f485`) retain their original `Apache-2.0` license terms. Do not alter license metadata without owner approval.
