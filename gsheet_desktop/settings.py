import os
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths


POLL_RANGE = (15, 600)
USAGE_MAX = 24


@dataclass(frozen=True)
class Settings:
    poll_seconds: int = 30
    usage_hours: int = 2

    @classmethod
    def clamped(cls, poll_seconds: int, usage_hours: int) -> "Settings":
        return cls(max(POLL_RANGE[0], min(poll_seconds, POLL_RANGE[1])),
                   max(0, min(usage_hours, USAGE_MAX)))


def settings_path() -> Path:
    override = os.environ.get("GSHEET_DESKTOP_SETTINGS")
    if override:
        return Path(override)
    # 실행 파일을 옮기거나 교체해도 각 사용자에게 설정이 남도록 앱 전용 폴더를 쓴다.
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    return Path(folder) / "settings.ini"


class SettingsStore:
    def __init__(self, qsettings: QSettings):
        self._settings = qsettings

    def _number(self, key: str, default: int) -> int:
        # ini 파일을 직접 고쳐 한 값이 깨졌더라도 다른 설정은 그대로 읽는다.
        try:
            return int(self._settings.value(key, default))
        except (TypeError, ValueError, OverflowError):
            return default

    def load(self) -> Settings:
        defaults = Settings()
        return Settings.clamped(self._number("poll_seconds", defaults.poll_seconds),
                                self._number("usage_hours", defaults.usage_hours))

    def save(self, settings: Settings) -> None:
        self._settings.setValue("poll_seconds", settings.poll_seconds)
        self._settings.setValue("usage_hours", settings.usage_hours)
        # QSettings는 기록을 미뤄 둘 수 있다. 저장 직후 종료해도 되도록 지금 반영한다.
        self._settings.sync()


def open_store() -> SettingsStore:
    # QSettings는 키와 값으로 설정을 다룬다. 두 운영체제 모두 같은 ini 형식을 쓴다.
    return SettingsStore(QSettings(str(settings_path()), QSettings.Format.IniFormat))
