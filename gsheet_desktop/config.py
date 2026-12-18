import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QStandardPaths


class ConfigError(Exception):
    """파일 내용은 제외하고 사용자에게 보여 줄 설명만 담는다."""

    def __init__(self, reason: str, path: Path | None = None):
        # 화면에서는 경로를 별도로 표시해 사용자가 경로만 복사할 수 있게 한다.
        self.reason = reason
        super().__init__(f"{reason}: {path}" if path else reason)


class ConfigMissing(ConfigError):
    """파일이 없을 때는 파일을 둘 폴더를 안내한다."""


@dataclass(frozen=True)
class Config:
    spreadsheet_id: str
    client_id: str
    # 객체가 디버깅 출력에 섞여도 보안 비밀이 드러나지 않게 한다.
    client_secret: str = field(repr=False)
    board_tab: str = "시트1"
    roster_tab: str = "명단"
    alerts_tab: str = "알림"
    app_tab: str = "데스크탑 앱"


def user_config_dir() -> Path:
    # 버전이 바뀌어 프로그램 폴더를 교체해도 계정별 설정은 같은 곳에서 읽는다.
    if "GSHEET_DESKTOP_HOME" in os.environ:
        return Path(os.environ["GSHEET_DESKTOP_HOME"])
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))


def config_path() -> Path:
    # 시험용 경로가 있으면 실제 설정을 건드리지 않고 그 파일만 사용한다.
    if "GSHEET_DESKTOP_CONFIG" in os.environ:
        return Path(os.environ["GSHEET_DESKTOP_CONFIG"])
    # 바로 가기 등으로 실행하면 현재 폴더가 달라질 수 있어 프로그램을 기준으로 찾는다.
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).parent
        # macOS에서 Finder에 보이는 앱은 실행 파일을 담은 .app 묶음이다.
        if sys.platform == "darwin":
            bundle = folder.parent.parent  # 이름.app/Contents/MacOS
            if bundle.suffix.lower() == ".app":
                folder = bundle.parent
        return folder / "config.json"
    return Path(__file__).resolve().parent.parent / "config.json"


def load_config(path: Path) -> Config:
    unreadable = "config.json을 읽을 수 없습니다"
    try:
        # Windows 편집기가 파일 앞에 붙일 수 있는 UTF-8 BOM도 허용한다.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ConfigMissing("config.json을 찾을 수 없습니다", path) from None
    except (OSError, ValueError):
        raise ConfigError(unreadable, path) from None

    if not isinstance(data, dict):
        raise ConfigError(unreadable, path)
    for name in ("spreadsheet_id", "client_id", "client_secret"):
        if not isinstance(data.get(name), str) or not data[name].strip():
            raise ConfigError(f"config.json에 {name} 값이 없습니다")

    tabs = data.get("tabs", {})
    if not isinstance(tabs, dict):
        raise ConfigError(unreadable, path)
    overrides = {}
    for tab in ("board", "roster", "alerts", "app"):
        if tab in tabs:
            if not isinstance(tabs[tab], str) or not tabs[tab].strip():
                raise ConfigError(unreadable, path)
            overrides[f"{tab}_tab"] = tabs[tab]
    return Config(data["spreadsheet_id"], data["client_id"], data["client_secret"], **overrides)
