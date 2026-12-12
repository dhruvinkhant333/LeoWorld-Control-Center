# Engineering Standards

Standards governing Python architecture, code quality, security, and maintainability in LeoWorld Control Center.

---

## 1. Python Style & Typing

- Target **Python `>= 3.12`** idioms (`StrEnum`, PEP 585 built-in generics `list[str]`, `tuple[str, ...]`, union syntax `X | None`).
- Keep domain models immutable (`@dataclass(frozen=True)`) in `src/leoworld_control_center/models/` with defensive factory parsing (`from_mapping`, `from_properties`) that degrades gracefully on corrupt inputs.
- Separate business logic and I/O into small, single-purpose helpers inside `core/` with shallow nesting and early returns. Avoid duplicating logic across pages or parsers.

## 2. Subprocess & Concurrency Discipline

- **No `shell=True`, no `sudo`.** Spawn subprocesses strictly via `AsyncCommandRunner` using allowlisted executables and fixed argument lists.
- Keep Qt UI responsiveness non-blocking: use `QProcess` for OS tools, `QTcpSocket` with explicit timeouts for localhost SLP probes, and bounded `QThreadPool` workers (`maxThreadCount = 1`, generation counters) for heavier read-only filesystem checks.
- Every service creating child threads or subprocesses must implement `.cleanup()` invoked cleanly from `MainWindow.closeEvent`.

## 3. Security & Privacy Hygiene

- Read-only diagnostics must never mutate target server configs, backup snapshots, Tailscale configs, or firewall zones.
- Never open authentication mod secret files; metadata checks must verify subpath symlink boundaries (`_check_safe_subpath`) and use descriptor-level `O_NOFOLLOW` + `fstat` guards on non-secret text files.
- Use `shlex.quote()` and `--` end-of-options markers whenever generating manual CLI commands shown to users.

## 4. Accessibility & KDE Desktop Craftsmanship

- Provide descriptive `setAccessibleName()` and `setAccessibleDescription()` metadata on actions, inputs, charts, and tables.
- Maintain `Alt+1`..`Alt+0` page navigation, `Ctrl+R`/`F5` refresh shortcuts, and full keyboard focusability (`StrongFocus`).
- Keep default dashboard views calm and low-noise; hide secondary alert tables until actual incidents arise.
