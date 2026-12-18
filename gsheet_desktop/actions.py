import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, Signal, Slot

from gsheet_desktop.alerts import (
    KIND_CANCEL, KIND_CHECK, KIND_CHECK_REPLY, KIND_RESERVE, KIND_TURN_REPLY, REPLY_DONE,
    TURN_USE, Alert, alert_row, closing_of, my_reservation, reply_to, waiting_servers,
)
from gsheet_desktop.board import STATUS_FREE, STATUS_IN_USE, Server, find_rows, is_mine, started_text
from gsheet_desktop.poller import error_message
from gsheet_desktop.sheets import SheetsError


Read = Callable[[], tuple[Server, ...]]
Write = Callable[[str, list[list[str]], str], None]
ReadAlerts = Callable[[], tuple[Alert, ...]]
Append = Callable[[list[str]], None]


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


def append_alert(read_alerts: ReadAlerts, append: Append, row: list[str],
                 sleep: Callable[[float], None] = time.sleep) -> None:
    # 여러 사람이 동시에 추가할 수 있어 성공 응답 뒤에도 내 줄이 남았는지 확인한다.
    # 재시도 때도 같은 ID를 써야 뒤늦게 두 줄이 보이더라도 한 번만 알린다.
    for _ in range(3):
        append(row)
        sleep(1)
        if any(alert.id == row[6] for alert in read_alerts()):
            return
    raise ActionError("append_failed")


def _other_user(read: Read, name: str, my_name: str) -> str:
    # 확인 요청과 예약은 모두 누른 뒤에도 남이 사용 중인 한 줄에만 보낼 수 있다.
    rows = find_rows(read(), name)
    if len(rows) != 1:
        raise ActionError("changed")
    server = rows[0]
    if server.status != STATUS_IN_USE or is_mine(server, my_name) or server.user in ("", "-"):
        raise ActionError("changed")
    return server.user


def request_check(read: Read, read_alerts: ReadAlerts, append: Append, name: str, my_name: str,
                  now: datetime, alert_id: str, sleep=time.sleep) -> None:
    # 표를 본 뒤 사용자가 바뀌었을 수 있어 지금 시트에 있는 이름을 받는 사람으로 쓴다.
    receiver = _other_user(read, name, my_name)
    if name in waiting_servers(read_alerts(), my_name, now):
        raise ActionError("waiting")
    row = alert_row(now, KIND_CHECK, name, my_name, alert_id, receiver=receiver)
    append_alert(read_alerts, append, row, sleep)


def respond_check(read: Read, write: Write, read_alerts: ReadAlerts, append: Append, request: Alert,
                  my_name: str, reply: str, now: datetime, alert_id: str, sleep=time.sleep) -> None:
    # 다른 PC에서 먼저 답했다면 사용 상태도 바꾸지 않는다.
    if reply_to(read_alerts(), request.id) is not None:
        raise ActionError("answered")
    if reply == REPLY_DONE:
        finish_use(read, write, request.server, my_name)
    row = alert_row(now, KIND_CHECK_REPLY, request.server, my_name, alert_id,
                    receiver=request.sender, content=reply, ref=request.id)
    append_alert(read_alerts, append, row, sleep)


def reserve(read: Read, read_alerts: ReadAlerts, append: Append, name: str, my_name: str,
            now: datetime, alert_id: str, sleep=time.sleep) -> None:
    _other_user(read, name, my_name)
    if my_reservation(read_alerts(), name, my_name) is not None:
        raise ActionError("reserved")
    append_alert(read_alerts, append, alert_row(now, KIND_RESERVE, name, my_name, alert_id), sleep)


def cancel_reservation(read_alerts: ReadAlerts, append: Append, name: str, my_name: str,
                       now: datetime, alert_id: str, sleep=time.sleep) -> None:
    reservation = my_reservation(read_alerts(), name, my_name)
    if reservation is None:
        raise ActionError("not_reserved")
    row = alert_row(now, KIND_CANCEL, name, my_name, alert_id, ref=reservation.id)
    append_alert(read_alerts, append, row, sleep)


def close_reservation(read_alerts: ReadAlerts, append: Append, reservation: Alert, my_name: str,
                      kind: str, content: str, receiver: str, now: datetime, alert_id: str,
                      sleep=time.sleep) -> None:
    # 대기열에서 기다리는 동안 다른 PC가 이미 마감했거나 시트에서 정리한 예약은 건너뛴다.
    alerts = read_alerts()
    if closing_of(alerts, reservation.id):
        return
    if not any(a.kind == KIND_RESERVE and a.id == reservation.id for a in alerts):
        return
    row = alert_row(now, kind, reservation.server, my_name, alert_id,
                    receiver=receiver, content=content, ref=reservation.id)
    append_alert(read_alerts, append, row, sleep)


def take_turn(read: Read, write: Write, read_alerts: ReadAlerts, append: Append, reservation: Alert,
              my_name: str, now: datetime, alert_id: str, sleep=time.sleep) -> None:
    # 먼저 사용 시작을 재확인한다. 그사이 다른 사람이 잡았다면 예약을 남긴다.
    start_use(read, write, reservation.server, my_name, now, sleep)
    close_reservation(read_alerts, append, reservation, my_name, KIND_TURN_REPLY,
                      TURN_USE, "-", now, alert_id, sleep)


def action_message(error: Exception) -> str:
    if isinstance(error, ActionError):
        messages = {
            "changed": "그사이 상태가 바뀌었습니다. 현황을 다시 읽습니다.",
            "taken": "다른 사람이 먼저 사용을 시작했습니다.",
            "duplicate": "같은 이름의 서버가 시트에 두 줄 이상 있어 바꿀 수 없습니다. 시트를 확인해 주세요.",
            "not_found": "시트에서 이 서버를 찾을 수 없습니다.",
            "append_failed": "알림을 기록하지 못했습니다. 잠시 뒤 다시 시도해 주세요.",
            "waiting": "이미 보낸 확인 요청의 응답을 기다리는 중입니다.",
            "answered": "이미 응답한 확인 요청입니다.",
            "reserved": "이미 예약한 서버입니다.",
            "not_reserved": "취소할 예약이 없습니다.",
        }
        if error.kind in messages:
            return messages[error.kind]
    if isinstance(error, SheetsError) and error.kind == "forbidden":
        message = "이 시트를 고칠 권한이 없습니다. 시트 공유 설정(편집자)을 확인해 주세요."
        return f"{message} ({error.detail})" if error.detail else message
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
        self._queue = deque()
        self._lock = threading.Lock()
        self._completed.connect(self._finish)

    def is_busy(self) -> bool:
        return self._active is not None

    def run(self, job: Callable[[], None], success_text: str,
            on_failure: Callable[[], None] | None = None) -> bool:
        if self.is_busy():
            return False
        self._start(job, success_text, on_failure)
        return True

    def enqueue(self, job: Callable[[], None], success_text: str,
                on_failure: Callable[[], None] | None = None) -> None:
        # 팝업은 답을 누르면 닫힌다. 다른 쓰기를 기다리는 동안에도 답을 보관한다.
        if self.is_busy():
            self._queue.append((job, success_text, on_failure))
        else:
            self.run(job, success_text, on_failure)

    def _start(self, job, success_text, on_failure) -> None:
        was_busy = self.is_busy()
        cancel = threading.Event()
        self._active = cancel
        self._on_failure = on_failure
        if not was_busy:
            self.busy_changed.emit(True)

        def work():
            # 로그아웃 직후 다시 로그인해도 이전 통신과 새 쓰기가 겹치지 않게 한다.
            with self._lock:
                if cancel.is_set():
                    return
                try:
                    job()
                except Exception as error:
                    # 성공 문구가 없는 자동 마감은 실패해도 다음 조회에서 조용히 재시도한다.
                    message = action_message(error) if success_text else ""
                    success = False
                else:
                    message = success_text
                    success = True
                if not cancel.is_set():
                    self._completed.emit(cancel, success, message)

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()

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
        # 결과를 처리하는 동안 취소되었으면 다음 계정의 작업에 손대지 않는다.
        if cancel is not self._active:
            return
        if self._queue:
            self._start(*self._queue.popleft())
        else:
            self._release()

    def _release(self) -> None:
        self._active = None
        self._on_failure = None
        self.busy_changed.emit(False)

    def cancel(self) -> None:
        self._queue.clear()
        if self._active is not None:
            self._active.set()
            self._release()

    def shutdown(self) -> None:
        self.cancel()
        if self._worker is not None:
            self._worker.join(timeout=2)
