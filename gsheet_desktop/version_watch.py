import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal, Slot

from gsheet_desktop import __version__
from gsheet_desktop.config import Config
from gsheet_desktop.sheets import HttpGet, a1, batch_get
from gsheet_desktop.version import VersionResult, VersionStatus, is_newer, latest_from_rows


def fetch_version(config: Config, token: str | None, http_get: HttpGet) -> str | None:
    """조회하지 못하면 None, 탭을 읽었지만 값이 없으면 빈 문자열을 돌려준다."""
    if not token:
        return None
    # 선택 탭이 없어도 현황·명단·알림을 읽는 요청은 성공해야 한다.
    rows, = batch_get(http_get, token, config.spreadsheet_id, [a1(config.app_tab, "A1:B")])
    return latest_from_rows(rows) or ""


class VersionWatch(QObject):
    found = Signal(str)
    checked = Signal(object, bool)
    _received = Signal(object, object, bool)

    def __init__(self, fetch: Callable[[], str | None], interval_seconds: float = 3600,
                 retry_seconds: float = 300):
        super().__init__()
        # 마지막 정상 결과와 자동으로 다시 안내할 필요가 없는 최고 버전은 다를 수 있다.
        self.result: VersionResult | None = None
        self.latest: str | None = None
        self.checking = False
        self._fetch = fetch
        self._interval = interval_seconds
        self._retry = retry_seconds
        self._cancel: threading.Event | None = None
        self._worker: threading.Thread | None = None
        self._manual_worker: threading.Thread | None = None
        self._received.connect(self._deliver)

    def start(self) -> None:
        if self._cancel is not None:
            return
        self._cancel = threading.Event()
        self._worker = threading.Thread(target=self._run, args=(self._cancel,), daemon=True)
        self._worker.start()

    def stop(self) -> None:
        self.checking = False
        if self._cancel is not None:
            self._cancel.set()
            self._cancel = None

    def check_now(self, fetch: Callable[[], str | None]) -> None:
        if self.checking or self._cancel is None:
            return
        self.checking = True
        # 자동 확인의 대기 시간을 그대로 두고 수동 요청만 별도 스레드에서 한 번 읽는다.
        self._manual_worker = threading.Thread(
            target=self._read, args=(self._cancel, fetch, True), daemon=True,
        )
        self._manual_worker.start()

    def _read(self, cancel: threading.Event, fetch: Callable[[], str | None], manual: bool) -> bool:
        try:
            value = fetch()
        except Exception:
            # 오류 원문에는 인증 정보가 섞일 수 있어 화면에는 결과만 전달한다.
            value = None
        result = VersionResult.compare(value, __version__)
        if not cancel.is_set() and (manual or result.status != VersionStatus.FAILED):
            self._received.emit(cancel, result, manual)
        return value is not None

    def _run(self, cancel: threading.Event) -> None:
        while not cancel.is_set():
            read_ok = self._read(cancel, self._fetch, False)
            # 토큰이 없거나 만료됐다면 현황 조회가 갱신할 시간을 둔다.
            # 빈 탭도 읽기에는 성공했으므로 값의 유무가 아닌 None 여부로 구분한다.
            delay = self._interval if read_ok else self._retry
            if cancel.wait(delay):
                return

    @Slot(object, object, bool)
    def _deliver(self, cancel: threading.Event, result: VersionResult, manual: bool) -> None:
        # 로그아웃 전 요청은 무시하되 이미 안내한 버전은 프로그램을 닫을 때까지 기억한다.
        if cancel is not self._cancel:
            return
        if manual:
            self.checking = False
        if result.status != VersionStatus.FAILED:
            self.result = result
        self.checked.emit(result, manual)
        if result.status == VersionStatus.NEW and is_newer(result.version, self.latest or __version__):
            self.latest = result.version
            # 수동 확인은 설정 창에서 같은 버전도 매번 안내한다.
            if not manual:
                self.found.emit(self.latest)

    def shutdown(self) -> None:
        self.stop()
        if self._worker is not None:
            self._worker.join(timeout=2)
        if self._manual_worker is not None:
            self._manual_worker.join(timeout=2)
