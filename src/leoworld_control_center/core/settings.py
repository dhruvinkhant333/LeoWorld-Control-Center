import json
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, Signal

from leoworld_control_center.models.settings import AppSettings


def default_settings_path() -> Path:
    config_dir = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.GenericConfigLocation
    )
    if not config_dir:
        config_dir = os.environ.get("XDG_CONFIG_HOME", "")
    base = Path(config_dir) if config_dir else (Path.home() / ".config")
    return base / "leoworld-control-center" / "settings.json"


class SettingsManager(QObject):
    """Safe atomic local JSON persistence for non-sensitive application preferences."""

    settings_changed = Signal(object)

    def __init__(
        self,
        config_path: Path | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._config_path = Path(config_path) if config_path else default_settings_path()
        self._settings = AppSettings()

    @property
    def config_path(self) -> Path:
        return self._config_path

    @property
    def current(self) -> AppSettings:
        return self._settings

    def load(self) -> AppSettings:
        if not self._config_path.exists():
            self._settings = AppSettings()
            return self._settings

        try:
            raw = json.loads(self._config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._settings = AppSettings.from_mapping(raw)
            else:
                self._settings = AppSettings()
        except (OSError, ValueError):
            self._settings = AppSettings()

        return self._settings

    def save(self, settings: AppSettings) -> bool:
        validated = AppSettings.from_mapping(settings.to_dict())
        payload = json.dumps(validated.to_dict(), indent=2) + "\n"
        tmp_path: Path | None = None
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._config_path.parent,
                prefix=".settings-",
                suffix=".tmp",
                delete=False,
            ) as handle:
                tmp_path = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self._config_path)
            tmp_path = None
        except OSError:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            return False

        self._settings = validated
        self.settings_changed.emit(validated)
        return True

    def reset(self) -> AppSettings:
        defaults = AppSettings()
        self.save(defaults)
        return defaults
