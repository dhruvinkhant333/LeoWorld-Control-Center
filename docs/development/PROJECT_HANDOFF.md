# Project Handoff & Readiness State

> Snapshot reflecting exact workspace status before publication or `v0.4` planning.

---

## 1. Export Snapshot & Original Local Repository Preservation

- **Public Export Origin:** This sanitized snapshot begins a clean public `main` baseline without carrying private historical commits (`0ef1bf8` / `c906a20`), which remain preserved in full inside the original local repository (`feature/v0.3-secure-remote-platform`).
- **Latest Verified Local Test Run:** `126 passed` (`QT_QPA_PLATFORM=offscreen`), full `ruff check` and AST syntax checks clean.

## 2. What Is Implemented vs Under Review vs Planned

| Scope | Status | Notes |
|---|---|---|
| `v0.1.0` – `v0.2.0` baseline | **Committed (`master` / `0ef1bf8`)** | Desktop integration, core `systemd`/`journalctl`/`df`/`btrfs`/`tailscale` read-only services, guarded start/stop/restart |
| `v0.3` Stages 1–5 | **In Review (uncommitted)** | Remote access posture, read-only players & offline UUIDv3 checks, performance history/sparklines, async backup verification & restore preflight, desktop alerts & settings migration |
| Repo Foundation & CI | **Added (uncommitted)** | Product/Architecture/Development docs, GitHub workflows, templates, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `AGENTS.md` |
| `v0.4` – `v1.0` | **Planned** | Independent service/privacy profiles, universal `ServerProfile` + `ServerAdapter`, Gameplay Studio/Builder Mode, MSMP, multi-server ops |

## 3. Remaining Publication Blockers Requiring Owner Decision

1. **Release Version & Tagging Decision:** `v0.3.0` remains under review with `pyproject.toml` / `__init__.py` still aligned to verified `0.2.0` baseline until release acceptance.
2. **GitHub Remote & Metadata Placeholders:** Replace `OWNER/LeoWorld-Control-Center` in `.github/ISSUE_TEMPLATE/config.yml` and add `<url type="homepage">` / `<developer>` in `packaging/org.leoworld.ControlCenter.metainfo.xml` once the final GitHub namespace is established.
3. **Commit & Publish Authorization:** Export remains uninitialized (`0` commits inside `~/Projects/LeoWorld-Control-Center-Public`) pending explicit owner approval to initialize, commit, create GitHub repo, and push.
