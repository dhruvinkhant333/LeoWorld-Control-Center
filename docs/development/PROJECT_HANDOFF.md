# Project Handoff & Readiness State

> Snapshot reflecting exact workspace status before publication or `v0.4` planning.

---

## 1. Repository & Git Baseline

- **Branch:** `main` (clean public staging initialization; zero inherited private commit history)
- **Upstream / Remotes:** None configured yet (`git remote -v` empty; zero tags; zero commits created yet)
- **Latest Verified Local Test Run:** `127 passed` (`QT_QPA_PLATFORM=offscreen`), `compileall` exited `0`, `git diff --check` exited `0`.

## 2. What Is Implemented vs Prepared vs Planned

| Scope | Status | Notes |
|---|---|---|
| `v0.1.0` – `v0.2.0` baseline | **Included** | Desktop integration, core `systemd`/`journalctl`/`df`/`btrfs`/`tailscale` read-only services, guarded start/stop/restart |
| `v0.3.0` Stages 1–5 | **Prepared (uncommitted)** | Remote access posture, read-only players & offline UUIDv3 checks, performance history/sparklines, async backup verification & restore preflight, desktop alerts & settings migration |
| Repo Foundation & CI | **Included (uncommitted)** | Product/Architecture/Development docs, GitHub workflows, templates, `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `AGENTS.md` |
| `v0.4` – `v1.0` | **Planned** | Independent service/privacy profiles, universal `ServerProfile` + `ServerAdapter`, Gameplay Studio/Builder Mode, MSMP, multi-server ops |

## 3. Remaining Release Gates Requiring Owner Decision

1. **Homepage URL Metadata:** `packaging/org.leoworld.ControlCenter.metainfo.xml` lacks `<url type="homepage">` (pending repository URL), causing `appstreamcli validate --no-net` to emit `url-homepage-missing`.
2. **Commit, Tag & Publish Authorization:** Nothing has been committed, tagged, or pushed in the public staging repository. Owner review required before creating the initial `v0.3.0` commit or GitHub remote.
