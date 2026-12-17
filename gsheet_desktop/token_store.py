import json
from dataclasses import asdict, dataclass, field

import keyring
from keyring.errors import KeyringError


@dataclass(frozen=True)
class StoredLogin:
    # 다음 로그인에 필요한 두 값만 보관한다. 접근 토큰은 매번 새로 받는다.
    refresh_token: str = field(repr=False)
    email: str


class MemoryTokenStore:
    """테스트에서는 실제 사용자 계정에 영향을 주지 않도록 메모리에만 보관한다."""

    def __init__(self):
        self._login = None

    def load(self) -> StoredLogin | None:
        return self._login

    def save(self, login: StoredLogin) -> None:
        self._login = login

    def clear(self) -> None:
        self._login = None


class KeyringTokenStore:
    # 같은 이름으로 Windows 자격 증명 관리자와 macOS 키체인에서 찾는다.
    _service = "gsheet-desktop"
    _user = "login"

    def __init__(self, backend=None):
        self._backend = keyring if backend is None else backend

    def load(self) -> StoredLogin | None:
        try:
            raw = self._backend.get_password(self._service, self._user)
            if raw is None:
                return None
            data = json.loads(raw)
            token, email = data["refresh_token"], data["email"]
        except (KeyringError, ValueError, TypeError, KeyError):
            # 저장소를 열지 못하거나 값이 깨진 경우에도 로그인 화면은 열려야 한다.
            return None
        if not all(isinstance(value, str) and value.strip() for value in (token, email)):
            return None
        return StoredLogin(token, email)

    def save(self, login: StoredLogin) -> None:
        # 두 값이 서로 다른 계정의 것이 되지 않도록 한 항목으로 저장한다.
        self._backend.set_password(self._service, self._user, json.dumps(asdict(login)))

    def clear(self) -> None:
        # 없는 항목만 건너뛴다. 실제 삭제 실패는 호출자가 알 수 있어야 한다.
        if self._backend.get_password(self._service, self._user) is not None:
            self._backend.delete_password(self._service, self._user)
