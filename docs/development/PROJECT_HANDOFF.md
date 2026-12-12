# Project Handoff & Readiness State

> Snapshot reflecting exact workspace status before publication or `v0.4` planning.

---

## 1. Repository & Git Baseline

- **Branch:** `main` (reconciled public history combining initial public hardening `0d5db21`–`822f485` with `v0.3.0` release candidate `e0f9859`)
- **Upstream / Remote:** `origin` → `https://github.com/dhruvinkhant333/LeoWorld-Control-Center.git`
- **Latest Verified Local Test Run:** Re-verified after reconciliation (see release verification output).

## 2. What Is Implemented vs Prepared vs Planned

| Scope | Status | Notes |
|---|---|---|
| `v0.1.0` – `v0.2.0` baseline | **Included** | Desktop integration, core `systemd`/`journalctl`/`df`/`btrfs`/`tailscale` read-only services, guarded start/stop/restart |
| `v0.3.0` Stages 1–5 + Hardening | **Reconciled on `main`** | Remote access posture, read-only players & offline UUIDv3 checks, performance history/sparklines, async backup verification & restore preflight, desktop alerts, live journal secret redaction, hardened desktop installer |
| Repo Foundation & CI | **Included on `main`** | Product/Architecture/Development docs, SHA-pinned GitHub workflows, templates, `LICENSE` (MIT; earlier `0d5db21`–`822f485` snapshots retain `Apache-2.0`), `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `AGENTS.md`, `.agents/` |
| `v0.4` – `v1.0` | **Planned** | Independent service/privacy profiles, universal `ServerProfile` + `ServerAdapter`, Gameplay Studio/Builder Mode, MSMP, multi-server ops |

## 3. Publication State & Remaining Release Gates

1. **Public Repository Metadata Completed:** [`packaging/org.leoworld.ControlCenter.metainfo.xml`](../../packaging/org.leoworld.ControlCenter.metainfo.xml), [`.github/ISSUE_TEMPLATE/config.yml`](../../.github/ISSUE_TEMPLATE/config.yml), [`SECURITY.md`](../../SECURITY.md), [`pyproject.toml`](../../pyproject.toml), and [`README.md`](../../README.md) now point to `https://github.com/dhruvinkhant333/LeoWorld-Control-Center` with `LeoWorld` developer identity and `MIT` licensing.
2. **Push & Tag Authorization:** Reconciled locally on `main`; awaiting explicit owner authorization before pushing to `origin/main` or creating a `v0.3.0` tag/release.
