import plistlib
import sys
from pathlib import Path
from xml.parsers.expat import ExpatError

from PySide6.QtCore import QSettings


HIDDEN_FLAG = "--hidden"
RUN_KEY = r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run"


def wants_hidden(argv: list[str]) -> bool:
    # 첫 항목은 프로그램 경로다. OS가 뒤에 붙인 실행 인자로 트레이 시작을 구분한다.
    return HIDDEN_FLAG in argv[1:]


def command_line(exe: str) -> str:
    # 공백이 들어간 경로도 하나의 실행 파일 이름으로 읽도록 따옴표를 붙인다.
    return f'"{exe}" {HIDDEN_FLAG}'


class WindowsAutostart:
    NAME = "gsheet-desktop"

    def __init__(self, run_key: QSettings, exe: str):
        self._run = run_key
        self._command = command_line(exe)

    def is_enabled(self) -> bool:
        # 예전 폴더에 있던 실행 파일을 가리키는 등록은 현재 프로그램을 켜 주지 못한다.
        return self._run.value(self.NAME) == self._command

    def set_enabled(self, enabled: bool) -> None:
        # Windows는 로그인할 때 현재 사용자의 Run 키에 있는 명령을 실행한다.
        # 다른 프로그램도 함께 쓰는 키이므로 우리 이름의 값만 바꾼다.
        if enabled:
            self._run.setValue(self.NAME, self._command)
        else:
            self._run.remove(self.NAME)
        self._run.sync()
        if self._run.status() != QSettings.Status.NoError:
            raise OSError("자동 실행 등록을 변경할 수 없습니다.")


class MacAutostart:
    LABEL = "kr.gsheet-desktop"

    def __init__(self, plist_path: Path, exe: str):
        self._path = plist_path
        self._args = [exe, HIDDEN_FLAG]

    def is_enabled(self) -> bool:
        try:
            data = plistlib.loads(self._path.read_bytes())
        except (OSError, plistlib.InvalidFileException, ExpatError, ValueError):
            return False
        return isinstance(data, dict) and data.get("ProgramArguments") == self._args

    def set_enabled(self, enabled: bool) -> None:
        # macOS는 로그인 때 LaunchAgents 폴더에서 프로그램별 실행 설정을 읽는다.
        # 경로와 인자를 따로 담으므로 경로에 따옴표를 덧붙이지 않는다.
        if enabled:
            data = {"Label": self.LABEL, "ProgramArguments": self._args, "RunAtLoad": True}
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_bytes(plistlib.dumps(data))
        else:
            self._path.unlink(missing_ok=True)


def system_autostart() -> WindowsAutostart | MacAutostart | None:
    # 소스로 실행하면 sys.executable은 Python 실행 파일을 가리킨다.
    if not getattr(sys, "frozen", False):
        return None
    if sys.platform == "win32":
        return WindowsAutostart(QSettings(RUN_KEY, QSettings.Format.NativeFormat), sys.executable)
    if sys.platform == "darwin":
        path = Path.home() / "Library" / "LaunchAgents" / f"{MacAutostart.LABEL}.plist"
        return MacAutostart(path, sys.executable)
    return None
