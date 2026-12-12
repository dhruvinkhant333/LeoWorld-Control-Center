from dataclasses import dataclass
import re


VALID_THEMES = ("obsidian", "slate")
VALID_REFRESH_INTERVALS = (5, 10, 15, 30, 60)
VALID_LOG_LIMITS = (200, 500, 1000, 2000)
VALID_PERF_HISTORY_LIMITS = (120, 360, 720, 1440)
VALID_CPU_WARN_THRESHOLDS = (70, 80, 85, 90, 95)
VALID_CPU_CRIT_THRESHOLDS = (80, 90, 95, 100, 120)
VALID_MEM_WARN_MIB = (1024, 1536, 1800, 2048, 3072)
VALID_MEM_CRIT_MIB = (1536, 2048, 2200, 2560, 4096)
VALID_SUSTAINED_SAMPLES = (2, 3, 5, 10)
VALID_NOTIFICATION_COOLDOWNS = (60, 300, 900, 1800)
DEFAULT_OWNER_USERNAME = ""
_MC_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,32}$")


@dataclass(frozen=True)
class AppSettings:
    """Validated local application preferences (no secrets)."""

    theme: str = "obsidian"
    refresh_interval_seconds: int = 5
    log_history_lines: int = 500
    log_auto_follow: bool = True
    log_wrap_lines: bool = False
    perf_history_max_samples: int = 360
    perf_cpu_warn_percent: int = 85
    perf_cpu_crit_percent: int = 95
    perf_mem_warn_mib: int = 1800
    perf_mem_crit_mib: int = 2200
    perf_sustained_samples: int = 3
    owner_minecraft_username: str = DEFAULT_OWNER_USERNAME
    notifications_enabled: bool = True
    tray_icon_enabled: bool = False
    notification_cooldown_seconds: int = 300
    notify_server_crash: bool = True
    notify_backup_failure: bool = True
    notify_low_disk: bool = True
    notify_exposure: bool = True
    notify_overload: bool = True

    @classmethod
    def from_mapping(cls, raw: dict) -> "AppSettings":
        theme = raw.get("theme", "obsidian")
        if theme not in VALID_THEMES:
            theme = "obsidian"

        refresh = raw.get("refresh_interval_seconds", 5)
        if not isinstance(refresh, int) or isinstance(refresh, bool) or refresh not in VALID_REFRESH_INTERVALS:
            refresh = 5

        log_lines = raw.get("log_history_lines", 500)
        if not isinstance(log_lines, int) or isinstance(log_lines, bool) or log_lines not in VALID_LOG_LIMITS:
            log_lines = 500

        auto_follow = raw.get("log_auto_follow", True)
        if not isinstance(auto_follow, bool):
            auto_follow = True

        wrap_lines = raw.get("log_wrap_lines", False)
        if not isinstance(wrap_lines, bool):
            wrap_lines = False

        perf_limit = raw.get("perf_history_max_samples", 360)
        if not isinstance(perf_limit, int) or isinstance(perf_limit, bool) or perf_limit not in VALID_PERF_HISTORY_LIMITS:
            perf_limit = 360

        cpu_warn = raw.get("perf_cpu_warn_percent", 85)
        if not isinstance(cpu_warn, int) or isinstance(cpu_warn, bool) or cpu_warn not in VALID_CPU_WARN_THRESHOLDS:
            cpu_warn = 85

        cpu_crit = raw.get("perf_cpu_crit_percent", 95)
        if not isinstance(cpu_crit, int) or isinstance(cpu_crit, bool) or cpu_crit not in VALID_CPU_CRIT_THRESHOLDS:
            cpu_crit = 95
        if cpu_crit < cpu_warn:
            cpu_crit = next((v for v in VALID_CPU_CRIT_THRESHOLDS if v >= cpu_warn), 120)

        mem_warn = raw.get("perf_mem_warn_mib", 1800)
        if not isinstance(mem_warn, int) or isinstance(mem_warn, bool) or mem_warn not in VALID_MEM_WARN_MIB:
            mem_warn = 1800

        mem_crit = raw.get("perf_mem_crit_mib", 2200)
        if not isinstance(mem_crit, int) or isinstance(mem_crit, bool) or mem_crit not in VALID_MEM_CRIT_MIB:
            mem_crit = 2200
        if mem_crit < mem_warn:
            mem_crit = next((v for v in VALID_MEM_CRIT_MIB if v >= mem_warn), 4096)

        sustained = raw.get("perf_sustained_samples", 3)
        if not isinstance(sustained, int) or isinstance(sustained, bool) or sustained not in VALID_SUSTAINED_SAMPLES:
            sustained = 3

        raw_owner = raw.get("owner_minecraft_username", DEFAULT_OWNER_USERNAME)
        if isinstance(raw_owner, str):
            trimmed_owner = raw_owner.strip()
            if trimmed_owner == "":
                owner_username = ""
            elif _MC_USERNAME_RE.match(trimmed_owner):
                # Preserve exact case: offline UUIDs depend on exact username casing.
                owner_username = trimmed_owner
            else:
                owner_username = DEFAULT_OWNER_USERNAME
        else:
            owner_username = DEFAULT_OWNER_USERNAME

        def _bool_pref(key: str, default: bool) -> bool:
            val = raw.get(key, default)
            return val if isinstance(val, bool) else default

        cooldown = raw.get("notification_cooldown_seconds", 300)
        if (
            not isinstance(cooldown, int)
            or isinstance(cooldown, bool)
            or cooldown not in VALID_NOTIFICATION_COOLDOWNS
        ):
            cooldown = 300

        return cls(
            theme=theme,
            refresh_interval_seconds=refresh,
            log_history_lines=log_lines,
            log_auto_follow=auto_follow,
            log_wrap_lines=wrap_lines,
            perf_history_max_samples=perf_limit,
            perf_cpu_warn_percent=cpu_warn,
            perf_cpu_crit_percent=cpu_crit,
            perf_mem_warn_mib=mem_warn,
            perf_mem_crit_mib=mem_crit,
            perf_sustained_samples=sustained,
            owner_minecraft_username=owner_username,
            notifications_enabled=_bool_pref("notifications_enabled", True),
            tray_icon_enabled=_bool_pref("tray_icon_enabled", False),
            notification_cooldown_seconds=cooldown,
            notify_server_crash=_bool_pref("notify_server_crash", True),
            notify_backup_failure=_bool_pref("notify_backup_failure", True),
            notify_low_disk=_bool_pref("notify_low_disk", True),
            notify_exposure=_bool_pref("notify_exposure", True),
            notify_overload=_bool_pref("notify_overload", True),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "theme": self.theme,
            "refresh_interval_seconds": self.refresh_interval_seconds,
            "log_history_lines": self.log_history_lines,
            "log_auto_follow": self.log_auto_follow,
            "log_wrap_lines": self.log_wrap_lines,
            "perf_history_max_samples": self.perf_history_max_samples,
            "perf_cpu_warn_percent": self.perf_cpu_warn_percent,
            "perf_cpu_crit_percent": self.perf_cpu_crit_percent,
            "perf_mem_warn_mib": self.perf_mem_warn_mib,
            "perf_mem_crit_mib": self.perf_mem_crit_mib,
            "perf_sustained_samples": self.perf_sustained_samples,
            "owner_minecraft_username": self.owner_minecraft_username,
            "notifications_enabled": self.notifications_enabled,
            "tray_icon_enabled": self.tray_icon_enabled,
            "notification_cooldown_seconds": self.notification_cooldown_seconds,
            "notify_server_crash": self.notify_server_crash,
            "notify_backup_failure": self.notify_backup_failure,
            "notify_low_disk": self.notify_low_disk,
            "notify_exposure": self.notify_exposure,
            "notify_overload": self.notify_overload,
        }
