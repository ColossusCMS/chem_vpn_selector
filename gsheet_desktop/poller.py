import threading
import time
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, Signal, Slot

from gsheet_desktop.auth import AuthError
from gsheet_desktop.board import Snapshot, build_snapshot
from gsheet_desktop.config import Config
from gsheet_desktop.settings import Settings
from gsheet_desktop.sheets import HttpGet, SheetsError, a1, batch_get


def next_delay(base: float, failures: int) -> float:
    # 연속 실패 때는 요청 간격을 늘려 서버에 부담을 주지 않는다.
    if failures <= 0:
        return base
    return max(base, (60, 120, 300)[min(failures, 3) - 1])


def waited(mono_start: float, mono_end: float, wall_start: float, wall_end: float) -> float:
    # macOS의 monotonic은 절전 중 멈추고, 벽시계만 쓰면 시각을 뒤로 고쳤을 때 절전을 놓친다.
    # 시각을 1분 넘게 앞당겨 절전으로 오인해도 실패 횟수를 초기화하고 빨리 재시도할 뿐이다.
    return max(mono_end - mono_start, wall_end - wall_start)


def woke(expected_seconds: float, actual_seconds: float) -> bool:
    return actual_seconds > expected_seconds + 60


def retry_delay(base: float, failures: int, since_wake: float | None) -> float:
    # 절전 직후에는 네트워크가 늦게 살아날 수 있어 첫 1분은 짧게 다시 시도한다.
    if failures > 0 and since_wake is not None and since_wake < 60:
        return 10
    return next_delay(base, failures)


def error_message(error: Exception) -> str:
    # 예기치 못한 예외에는 요청 주소 등이 있을 수 있으므로 원문을 출력하지 않는다.
    if isinstance(error, (AuthError, SheetsError)) and error.kind == "network":
        return "구글에 연결할 수 없습니다. 네트워크를 확인해 주세요."
    if isinstance(error, AuthError) or isinstance(error, SheetsError) and error.kind == "auth":
        return "로그인이 유효하지 않습니다. 다시 로그인해 주세요."
    if isinstance(error, SheetsError):
        if error.kind == "forbidden":
            message = "이 시트를 볼 권한이 없습니다. 시트 공유 설정을 확인해 주세요."
            return f"{message} ({error.detail})" if error.detail else message
        if error.kind == "not_found":
            return "시트를 찾을 수 없습니다. config.json의 spreadsheet_id를 확인해 주세요."
        if error.kind == "bad_range":
            message = "시트에서 탭을 찾을 수 없습니다. config.json의 탭 이름을 확인해 주세요."
            return f"{message} ({error.detail})" if error.detail else message
        if error.kind == "rate_limited":
            return "구글 요청 한도를 넘었습니다. 잠시 뒤 다시 시도합니다."
        if error.detail:
            return f"시트를 읽지 못했습니다: {error.detail}"
    return "시트를 읽지 못했습니다."


def fetch_snapshot(config: Config, token: str, email: str, http_get: HttpGet,
                   now: datetime) -> Snapshot:
    # 서버 사용 상태와 확인 요청을 같은 조회 결과로 판단하도록 한 번에 읽는다.
    ranges = [a1(config.board_tab, "A2:E"), a1(config.roster_tab, "A2:B"),
              a1(config.alerts_tab, "A2:H")]
    board, roster, alerts = batch_get(http_get, token, config.spreadsheet_id, ranges)
    return build_snapshot(board, roster, email, now, alerts)


class Poller(QObject):
    snapshot_ready = Signal(object)
    failed = Signal(str)
    _result = Signal(object, object)

    def __init__(self, fetch: Callable[[], Snapshot], interval_seconds: float = Settings().poll_seconds):
        super().__init__()
        self._fetch = fetch
        self._interval = interval_seconds
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._wake: threading.Event | None = None
        self._result.connect(self._deliver)

    def start(self) -> None:
        with self._lock:
            if self._wake is not None:
                return
            # 로그인마다 새 Event를 쓴다. 이전 요청이 진행 중이면 같은 스레드가
            # 그 요청을 끝낸 직후 새 계정으로 조회하므로 작업 스레드가 겹치지 않는다.
            self._wake = threading.Event()
            if self._worker is None:
                self._worker = threading.Thread(target=self._run, daemon=True)
                self._worker.start()

    def stop(self) -> None:
        with self._lock:
            if self._wake is not None:
                self._wake.set()
                self._wake = None

    def set_interval(self, seconds: float) -> None:
        with self._lock:
            self._interval = seconds
            # 예전 대기 시간이 길어도 새 설정을 저장하는 순간 한 번 조회한다.
            if self._wake is not None:
                self._wake.set()

    def refresh_now(self) -> None:
        with self._lock:
            if self._wake is not None:
                self._wake.set()

    def is_running(self) -> bool:
        return self._wake is not None

    def _run(self) -> None:
        wake = None
        failures = 0
        woke_at = None
        while True:
            with self._lock:
                if self._wake is None:
                    self._worker = None
                    return
                if wake is not self._wake:
                    failures = 0
                    woke_at = None
                    wake = self._wake
                interval = self._interval
                wake.clear()

            # 통신하는 동안에는 잠금을 잡지 않아 화면에서 즉시 중단을 요청할 수 있다.
            try:
                snapshot = self._fetch()
            except Exception as error:
                failures += 1
                self._result.emit(wake, error_message(error))
            else:
                failures = 0
                self._result.emit(wake, snapshot)

            # sleep과 달리 Event.wait는 수동 새로 고침과 로그아웃 때 바로 깨어난다.
            # 느린 통신을 절전으로 오인하지 않도록 요청이 끝난 뒤의 대기 시간만 잰다.
            # 깨어난 뒤의 재시도 시간은 시각 변경의 영향을 받지 않도록 monotonic으로만 잰다.
            mono_start = time.monotonic()
            since_wake = None if woke_at is None else mono_start - woke_at
            delay = retry_delay(interval, failures, since_wake)
            wall_start = time.time()
            wake.wait(delay)
            wall_end = time.time()
            mono_end = time.monotonic()
            if woke(delay, waited(mono_start, mono_end, wall_start, wall_end)):
                failures = 0
                woke_at = mono_end

    @Slot(object, object)
    def _deliver(self, wake: threading.Event, result: Snapshot | str) -> None:
        # Qt가 화면 스레드에서 이 슬롯을 부르기 전에 로그아웃했을 수도 있다.
        # 중단 후 재로그인했더라도 이전 Event로 도착한 결과는 버린다.
        if wake is not self._wake:
            return
        if isinstance(result, str):
            self.failed.emit(result)
        else:
            self.snapshot_ready.emit(result)

    def shutdown(self) -> None:
        self.stop()
        worker = self._worker
        if worker is not None:
            worker.join(timeout=2)
