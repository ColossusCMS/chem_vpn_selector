import threading
import time
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, Signal, Slot

from gsheet_desktop.board import STATUS_FREE, STATUS_IN_USE, Server, find_rows, is_mine, started_text
from gsheet_desktop.poller import error_message
from gsheet_desktop.sheets import SheetsError


Read = Callable[[], tuple[Server, ...]]
Write = Callable[[str, list[list[str]], str], None]


class ActionError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def _current(read: Read, name: str) -> Server:
    # 화면을 본 뒤 시트의 줄 순서가 바뀌었을 수 있다. 쓰기 직전에 이름으로 다시 찾는다.
    rows = find_rows(read(), name)
    if not rows:
        raise ActionError("not_found")
    if len(rows) > 1:
        raise ActionError("duplicate")
    return rows[0]


def start_use(read: Read, write: Write, name: str, my_name: str, now: datetime,
              sleep: Callable[[float], None] = time.sleep) -> None:
    server = _current(read, name)
    if server.status != STATUS_FREE:
        raise ActionError("changed")
    row = server.row
    write(f"B{row}:D{row}", [[STATUS_IN_USE, my_name, started_text(now)]], "USER_ENTERED")

    # 두 사람이 동시에 '사용 가능'을 읽을 수 있다. 잠시 뒤에도 내 표시가 남았는지 본다.
    sleep(2)
    rows = find_rows(read(), name)
    if len(rows) != 1 or not is_mine(rows[0], my_name):
        raise ActionError("taken")


def _my_row(read: Read, name: str, my_name: str) -> int:
    server = _current(read, name)
    if not is_mine(server, my_name):
        raise ActionError("changed")
    return server.row


def finish_use(read: Read, write: Write, name: str, my_name: str) -> None:
    row = _my_row(read, name, my_name)
    # 마지막 칸에 빈 문자열을 보내야 이전 사용자의 이유도 지워진다.
    write(f"B{row}:E{row}", [[STATUS_FREE, "-", "-", ""]], "USER_ENTERED")


def set_reason(read: Read, write: Write, name: str, my_name: str, reason: str) -> None:
    row = _my_row(read, name, my_name)
    write(f"E{row}", [[reason.strip()[:200]]], "RAW")


def action_message(error: Exception) -> str:
    if isinstance(error, ActionError):
        messages = {
            "changed": "그사이 상태가 바뀌었습니다. 현황을 다시 읽습니다.",
            "taken": "다른 사람이 먼저 사용을 시작했습니다.",
            "duplicate": "같은 이름의 서버가 시트에 두 줄 이상 있어 바꿀 수 없습니다. 시트를 확인해 주세요.",
            "not_found": "시트에서 이 서버를 찾을 수 없습니다.",
        }
        if error.kind in messages:
            return messages[error.kind]
    if isinstance(error, SheetsError) and error.kind == "forbidden":
        return "이 시트를 고칠 권한이 없습니다. 시트 공유 설정(편집자)을 확인해 주세요."
    return error_message(error)


class ActionRunner(QObject):
    done = Signal(str)
    failed = Signal(str)
    busy_changed = Signal(bool)
    _completed = Signal(object, bool, str)

    def __init__(self):
        super().__init__()
        self._worker: threading.Thread | None = None
        self._active: threading.Event | None = None
        self._on_failure: Callable[[], None] | None = None
        self._lock = threading.Lock()
        self._completed.connect(self._finish)

    def is_busy(self) -> bool:
        return self._active is not None

    def run(self, job: Callable[[], None], success_text: str,
            on_failure: Callable[[], None] | None = None) -> bool:
        if self.is_busy():
            return False
        cancel = threading.Event()
        self._active = cancel
        self._on_failure = on_failure
        self.busy_changed.emit(True)

        def work():
            # 로그아웃 직후 다시 로그인해도 이전 통신과 새 쓰기가 겹치지 않게 한다.
            with self._lock:
                if cancel.is_set():
                    return
                try:
                    job()
                except Exception as error:
                    message = action_message(error)
                    success = False
                else:
                    message = success_text
                    success = True
                if not cancel.is_set():
                    self._completed.emit(cancel, success, message)

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()
        return True

    @Slot(object, bool, str)
    def _finish(self, cancel: threading.Event, success: bool, message: str) -> None:
        # 작업 도중 로그아웃했다면 이미 화면 스레드로 보낸 결과도 버린다.
        if cancel is not self._active:
            return
        if success:
            self.done.emit(message)
        else:
            if self._on_failure is not None:
                self._on_failure()
            self.failed.emit(message)
        self._release()

    def _release(self) -> None:
        self._active = None
        self._on_failure = None
        self.busy_changed.emit(False)

    def cancel(self) -> None:
        if self._active is not None:
            self._active.set()
            self._release()

    def shutdown(self) -> None:
        self.cancel()
        if self._worker is not None:
            self._worker.join(timeout=2)
