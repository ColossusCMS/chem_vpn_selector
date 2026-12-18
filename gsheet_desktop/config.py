import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QStandardPaths


class ConfigError(Exception):
    """파일 내용은 제외하고 사용자에게 보여 줄 설명만 담는다."""


class ConfigMissing(ConfigError):
    """처음 실행한 경우에는 오류 경로 대신 설정 파일을 받는 방법을 안내한다."""


@dataclass(frozen=True)
class Config:
    spreadsheet_id: str
    client_id: str
    # 객체가 디버깅 출력에 섞여도 보안 비밀이 드러나지 않게 한다.
    client_secret: str = field(repr=False)
    board_tab: str = "시트1"
    roster_tab: str = "명단"
    alerts_tab: str = "알림"


def user_config_dir() -> Path:
    # 버전이 바뀌어 프로그램 폴더를 교체해도 계정별 설정은 같은 곳에서 읽는다.
    if "GSHEET_DESKTOP_HOME" in os.environ:
        return Path(os.environ["GSHEET_DESKTOP_HOME"])
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))


def config_path() -> Path:
    # 시험용 경로가 있으면 실제 설정을 건드리지 않고 그 파일만 사용한다.
    if "GSHEET_DESKTOP_CONFIG" in os.environ:
        return Path(os.environ["GSHEET_DESKTOP_CONFIG"])
    saved = user_config_dir() / "config.json"
    if saved.exists():
        return saved
    # 바로 가기 등으로 실행하면 현재 폴더가 달라질 수 있어 프로그램을 기준으로 찾는다.
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "config.json"
    return Path(__file__).resolve().parent.parent / "config.json"


def import_config(source: Path) -> Path:
    # 잘못 고른 파일로 기존 설정을 덮어쓰지 않도록 폴더를 만들기 전에 검사한다.
    load_config(source)
    target = user_config_dir() / "config.json"
    if target.exists() and source.samefile(target):
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    # 복사가 중단돼도 원래 파일을 보존하도록 같은 드라이브에서 복사를 끝낸 뒤 교체한다.
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        copy = Path(folder) / target.name
        shutil.copyfile(source, copy)
        copy.replace(target)
    return target


def load_config(path: Path) -> Config:
    unreadable = f"config.json을 읽을 수 없습니다: {path}"
    try:
        # Windows 편집기가 파일 앞에 붙일 수 있는 UTF-8 BOM도 허용한다.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ConfigMissing(f"config.json을 찾을 수 없습니다: {path}") from None
    except (OSError, ValueError):
        raise ConfigError(unreadable) from None

    if not isinstance(data, dict):
        raise ConfigError(unreadable)
    for name in ("spreadsheet_id", "client_id", "client_secret"):
        if not isinstance(data.get(name), str) or not data[name].strip():
            raise ConfigError(f"config.json에 {name} 값이 없습니다")

    tabs = data.get("tabs", {})
    if not isinstance(tabs, dict):
        raise ConfigError(unreadable)
    overrides = {}
    for tab in ("board", "roster", "alerts"):
        if tab in tabs:
            if not isinstance(tabs[tab], str) or not tabs[tab].strip():
                raise ConfigError(unreadable)
            overrides[f"{tab}_tab"] = tabs[tab]
    return Config(data["spreadsheet_id"], data["client_id"], data["client_secret"], **overrides)
