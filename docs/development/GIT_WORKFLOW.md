# Git Workflow & Release Governance

---

## 1. Public Repository Origin & Branching Model

- **Sanitized Public Snapshot:** This public repository begins from a clean, sanitized initial snapshot on `main`, while earlier private development history (`v0.1.0`–`v0.2.0`) remains preserved locally in the original private development repository.
- **`main` *(Target Stable Branch)*:** Protected integration branch for reviewed, CI-passing releases.
- **Feature & Fix Branches:** Focused branches per milestone or defect (`feature/<topic>`, `fix/<issue>`, `docs/<topic>`).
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
- **License Governance:** Software and bundled assets are licensed under **Apache License 2.0** (`Apache-2.0`; AppStream metadata `FSFAP`). Upstream runtime/dev dependencies (`PySide6`, `shiboken6`, `pytest`, etc.) remain governed by their respective licenses.
