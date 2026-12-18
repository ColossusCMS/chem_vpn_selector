import threading
import time
from collections.abc import Callable

from keyring.errors import KeyringError
from PySide6.QtCore import QObject, Signal, Slot

from gsheet_desktop.auth import AuthError, Tokens
from gsheet_desktop.token_store import StoredLogin


_EXPIRED = "로그인 정보가 만료되었습니다. 다시 로그인해 주세요."
_MESSAGES = {
    "denied": "구글 로그인에서 권한을 허용하지 않았습니다.",
    "timeout": "5분 안에 로그인이 끝나지 않았습니다. 다시 시도해 주세요.",
    "network": "구글에 연결할 수 없습니다. 네트워크를 확인해 주세요.",
}


def restore_delay(attempts: int) -> int:
    # 부팅 직후에는 네트워크가 곧 연결될 수 있다. 실패가 이어지면 요청 간격을 늘린다.
    return 10 if attempts < 6 else 60


class Account(QObject):
    state_changed = Signal(str)
    failed = Signal(str)
    # Qt 위젯은 화면 스레드에서만 바꿀 수 있다. 작업 결과는 신호로 그쪽에 보낸다.
    _completed = Signal(object, object)
    _expired = Signal(object)

    def __init__(self, store, login_flow: Callable[[threading.Event], Tokens],
                 refresher: Callable[[str], Tokens], clock: Callable[[], float] = time.time):
        super().__init__()
        self._store = store
        self._login_flow = login_flow
        self._refresher = refresher
        self._clock = clock
        self._state = "signed_out"
        self._login: StoredLogin | None = None
        self._tokens: Tokens | None = None
        self._cancel = threading.Event()
        self._workers: list[threading.Thread] = []
        # 갱신 응답을 기다리는 동안에도 화면에서 로그아웃할 수 있게 잠금을 나눈다.
        self._lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self._completed.connect(self._finish)
        self._expired.connect(self._expire_login)

    def state(self) -> str:
        return self._state

    def email(self) -> str | None:
        if self._login and self._state in ("signed_in", "offline"):
            return self._login.email
        return None

    def _set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.state_changed.emit(state)

    def restore(self) -> None:
        if self._state not in ("signed_out", "offline"):
            return
        login = self._store.load()
        if login is None:
            self._login = None
            self._set_state("signed_out")
            return
        self._login = login
        self._start("restoring", lambda cancel: self._refresher(login.refresh_token))

    def sign_in(self) -> None:
        if self._state == "signed_out":
            self._start("signing_in", self._login_flow)

    def _start(self, state: str, job: Callable[[threading.Event], Tokens]) -> None:
        # 시도마다 새 취소 표시를 쓴다. 이전 요청의 늦은 응답을 구별하는 역할도 한다.
        cancel = threading.Event()
        self._cancel = cancel
        self._set_state(state)

        def work():
            try:
                result = job(cancel)
            except AuthError as error:
                result = error
            except Exception:
                # 예상하지 못한 오류에도 원본 예외나 요청 정보는 화면에 내보내지 않는다.
                result = AuthError("other")
            if not cancel.is_set():
                self._completed.emit(cancel, result)

        # 브라우저와 네트워크를 기다리는 일만 작업 스레드가 맡는다.
        # 종료 시 응답이 늦는 서버 때문에 프로세스가 계속 남지 않게 한다.
        self._workers = [worker for worker in self._workers if worker.is_alive()]
        worker = threading.Thread(target=work, daemon=True)
        self._workers.append(worker)
        worker.start()

    @Slot(object, object)
    def _finish(self, cancel: threading.Event, result: Tokens | AuthError) -> None:
        if cancel is not self._cancel or cancel.is_set():
            return
        restoring = self._state == "restoring"
        if isinstance(result, AuthError):
            if restoring and result.kind == "invalid_grant":
                self._expire_login(cancel)
                return
            # 일시적인 연결 실패에서는 저장된 로그인을 남겨 다시 시도할 수 있게 한다.
            self._set_state("offline" if restoring else "signed_out")
            if result.kind != "cancelled":
                fallback = f"로그인에 실패했습니다: {result.detail}" if result.detail else "로그인에 실패했습니다."
                self.failed.emit(_MESSAGES.get(result.kind, fallback))
            return

        if restoring:
            # 갱신 응답에는 이메일과 갱신 토큰이 생략될 수 있다.
            login = StoredLogin(self._login.refresh_token, result.email or self._login.email)
        else:
            login = StoredLogin(result.refresh_token, result.email)
        if login != self._login:
            try:
                self._store.save(login)
            except KeyringError:
                self._set_state("offline" if restoring else "signed_out")
                self.failed.emit("로그인에 실패했습니다: keyring")
                return
        with self._lock:
            self._login = login
            self._tokens = result
        self._set_state("signed_in")

    def cancel(self) -> None:
        if self._state == "signing_in":
            self._cancel.set()
            self._set_state("signed_out")

    def sign_out(self) -> None:
        with self._lock:
            self._cancel.set()
            self._tokens = None
            self._login = None
        try:
            self._store.clear()
        except KeyringError:
            self._set_state("signed_out")
            self.failed.emit("로그인에 실패했습니다: keyring")
            return
        self._set_state("signed_out")

    @Slot(object)
    def _expire_login(self, cancel: threading.Event) -> None:
        # 다른 계정으로 재로그인한 뒤에 도착한 갱신 실패는 무시한다.
        if cancel is self._cancel and self._login is not None:
            self.sign_out()
            self.failed.emit(_EXPIRED)

    def cached_access_token(self) -> str | None:
        # 선택적인 버전 조회 때문에 토큰 갱신이나 로그인 만료 처리가 일어나지 않게 한다.
        with self._lock:
            if self._state != "signed_in" or self._cancel.is_set() or self._tokens is None:
                return None
            return self._tokens.access_token

    def access_token(self) -> str:
        # 조회 스레드가 동시에 요청해도 첫 번째 스레드만 갱신하도록 한다.
        with self._refresh_lock:
            with self._lock:
                cancel = self._cancel
                if self._state != "signed_in" or cancel.is_set():
                    raise AuthError("other", "로그인되어 있지 않습니다")
                if self._tokens.expires_at - self._clock() > 60:
                    return self._tokens.access_token
                login = self._login

            try:
                tokens = self._refresher(login.refresh_token)
            except AuthError as error:
                if error.kind == "invalid_grant":
                    cancel.set()
                    self._expired.emit(cancel)
                raise

            with self._lock:
                # 통신 중 로그아웃했으면 이전 계정의 토큰을 되살리지 않는다.
                if cancel is not self._cancel or cancel.is_set():
                    raise AuthError("other", "로그인되어 있지 않습니다")
                self._tokens = tokens
                if tokens.email:
                    self._login = StoredLogin(login.refresh_token, tokens.email)
                return tokens.access_token

    def shutdown(self) -> None:
        # 여러 번 취소하고 재시도했어도 전체 대기 시간을 2초로 제한한다.
        self._cancel.set()
        deadline = time.monotonic() + 2
        for worker in self._workers:
            worker.join(max(0, deadline - time.monotonic()))
