import base64
import hashlib
import json
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

from gsheet_desktop.config import Config

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = ("https://www.googleapis.com/auth/spreadsheets", "openid", "email")
HttpPost = Callable[[str, dict[str, str]], dict]


class AuthError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        # 원본 응답이나 요청을 예외에 담으면 로그인 정보가 화면에 노출될 수 있다.
        super().__init__(kind)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class Tokens:
    # 접근 토큰은 API 요청에 쓰고, 갱신 토큰은 만료된 접근 토큰을 다시 받을 때 쓴다.
    access_token: str = field(repr=False)
    expires_at: float
    refresh_token: str | None = field(repr=False)
    email: str | None


def make_pkce() -> tuple[str, str]:
    # PKCE는 로그인 시작 때 비밀 난수의 해시만 보내고 코드 교환 때 원본을 보낸다.
    # 브라우저에서 돌아온 코드만 가로챈 다른 프로그램은 토큰을 받을 수 없다.
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_auth_url(client_id: str, redirect_uri: str, state: str, challenge: str) -> str:
    # 다음 실행 때 브라우저를 다시 열지 않도록 갱신 토큰도 요청한다.
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
    })


def _error_name(value: object) -> str:
    # 브라우저나 서버가 보낸 임의의 문자열 대신 OAuth 오류 이름만 화면에 전달한다.
    known = {
        "invalid_request", "invalid_client", "invalid_grant", "invalid_scope",
        "unauthorized_client", "unsupported_grant_type", "unsupported_response_type",
        "access_denied", "server_error", "temporarily_unavailable", "redirect_uri_mismatch",
        "org_internal", "admin_policy_enforced", "disallowed_useragent",
    }
    return value if isinstance(value, str) and value in known else ""


def parse_redirect(path: str, expected_state: str) -> str:
    # state가 일치해야 우리가 방금 연 브라우저의 응답으로 받아들인다.
    params = parse_qs(urlsplit(path).query, keep_blank_values=True)
    if params.get("state") != [expected_state]:
        raise AuthError("other")
    if "error" in params:
        error = params["error"][0]
        if error == "access_denied":
            raise AuthError("denied")
        raise AuthError("other", _error_name(error))
    codes = params.get("code", [])
    if len(codes) != 1 or not codes[0]:
        raise AuthError("other")
    return codes[0]


def email_from_id_token(id_token: str) -> str:
    # 구글 토큰 주소에서 HTTPS로 직접 받은 ID 토큰에서 표시용 이메일만 읽는다.
    # 이 경로에서는 서명을 별도로 검증하지 않으므로 외부 입력의 인증에 쓰지 않는다.
    try:
        header, payload, signature = id_token.split(".")
        raw = base64.b64decode(payload + "=" * (-len(payload) % 4), altchars=b"-_", validate=True)
        email = json.loads(raw)["email"]
    except (ValueError, TypeError, KeyError, AttributeError):
        raise AuthError("other") from None
    if not header or not signature or not isinstance(email, str) or not email.strip():
        raise AuthError("other")
    return email


def _tokens(data: dict, now: float, *, initial: bool) -> Tokens:
    access = data.get("access_token")
    lifetime = data.get("expires_in")
    if not isinstance(access, str) or not access or type(lifetime) is not int or lifetime <= 0:
        raise AuthError("other")
    # 처음 로그인할 때만 갱신 토큰이 필수다. 갱신 응답에는 기존 값을 그대로 쓴다.
    refresh = data.get("refresh_token") if initial else None
    if initial and (not isinstance(refresh, str) or not refresh or "id_token" not in data):
        raise AuthError("other")
    email = email_from_id_token(data["id_token"]) if "id_token" in data else None
    return Tokens(access, now + lifetime, refresh, email)


def exchange_code(http_post: HttpPost, client_id: str, client_secret: str, code: str,
                  verifier: str, redirect_uri: str, now: float) -> Tokens:
    # 인증 코드는 일회용 교환권이다. 시트 API에 쓸 접근 토큰으로 바꾼다.
    data = http_post(TOKEN_URL, {
        "grant_type": "authorization_code", "code": code, "client_id": client_id,
        "client_secret": client_secret, "redirect_uri": redirect_uri, "code_verifier": verifier,
    })
    return _tokens(data, now, initial=True)


def refresh_tokens(http_post: HttpPost, client_id: str, client_secret: str,
                   refresh_token: str, now: float) -> Tokens:
    data = http_post(TOKEN_URL, {
        "grant_type": "refresh_token", "refresh_token": refresh_token,
        "client_id": client_id, "client_secret": client_secret,
    })
    return _tokens(data, now, initial=False)


def post_form(url: str, fields: dict[str, str]) -> dict:
    # 보안 비밀이 URL이나 브라우저 기록에 남지 않도록 폼 본문으로 보낸다.
    body = urlencode(fields).encode("ascii")
    try:
        try:
            with urlopen(url, data=body, timeout=15) as response:
                data = json.load(response)
        except HTTPError as error:
            with error:
                try:
                    data = json.load(error)
                except ValueError:
                    data = {}
            name = _error_name(data.get("error")) if isinstance(data, dict) else ""
            if error.code == 400 and name == "invalid_grant":
                raise AuthError("invalid_grant") from None
            raise AuthError("other", f"HTTP {error.code} {name}".rstrip()) from None
    except (OSError, HTTPException):
        raise AuthError("network") from None
    except ValueError:
        raise AuthError("other") from None
    if not isinstance(data, dict):
        raise AuthError("other")
    return data


class _RedirectHandler(BaseHTTPRequestHandler):
    # 브라우저가 연결만 하고 요청을 보내지 않아도 취소 버튼이 작동해야 한다.
    timeout = 0.1

    def log_message(self, format, *args):
        # 기본 로그는 주소에 포함된 일회용 인증 코드까지 출력하므로 끈다.
        pass

    def do_GET(self):
        # 브라우저의 아이콘 요청 등은 로그인 결과로 취급하지 않는다.
        path, _, query = self.path.partition("?")
        params = parse_qs(query, keep_blank_values=True)
        if path != "/" or not ("code" in params or "error" in params):
            self.send_error(404)
            return
        self.server.redirect_path = self.path
        if "error" in params:
            message = "로그인이 취소되었습니다. 이 창을 닫고 프로그램에서 다시 시도해 주세요."
        else:
            message = "로그인이 끝났습니다. 이 창을 닫고 프로그램으로 돌아가세요."
        body = f'<!doctype html><html lang="ko"><meta charset="utf-8"><p>{message}</p></html>'.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)


class RedirectReceiver:
    def __init__(self) -> None:
        # 외부 서버 없이 브라우저에서 결과를 돌려받는 임시 주소다.
        # 이 PC 안에서만 접속할 수 있게 하고 빈 포트는 운영체제가 고른다.
        self._server = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
        self._server.redirect_path = None
        self.redirect_uri = f"http://127.0.0.1:{self._server.server_port}"

    def wait(self, timeout_seconds: float, cancel: threading.Event) -> str:
        deadline = time.monotonic() + timeout_seconds
        while self._server.redirect_path is None:
            if cancel.is_set():
                raise AuthError("cancelled")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AuthError("timeout")
            # 브라우저를 닫아 버려도 짧은 간격으로 취소와 만료를 확인한다.
            self._server.timeout = min(remaining, 0.05)
            self._server.handle_request()
        return self._server.redirect_path

    def close(self) -> None:
        self._server.server_close()


def run_login_flow(config: Config, cancel: threading.Event,
                   open_browser: Callable[[str], object] = webbrowser.open,
                   http_post: HttpPost = post_form,
                   timeout_seconds: float = 300) -> Tokens:
    receiver = RedirectReceiver()
    try:
        verifier, challenge = make_pkce()
        state = secrets.token_urlsafe(32)
        url = build_auth_url(config.client_id, receiver.redirect_uri, state, challenge)
        # 비밀번호를 프로그램이 받지 않도록 기본 브라우저에서 구글에 직접 로그인한다.
        if open_browser(url) is False:
            raise AuthError("other")
        path = receiver.wait(timeout_seconds, cancel)
        code = parse_redirect(path, state)
    finally:
        # 취소, 거부, 시간 초과에도 포트를 반납하고 토큰을 받는 동안에는 열어 두지 않는다.
        receiver.close()
    if cancel.is_set():
        raise AuthError("cancelled")
    return exchange_code(http_post, config.client_id, config.client_secret, code,
                         verifier, receiver.redirect_uri, time.time())
