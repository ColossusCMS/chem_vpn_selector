import base64
import hashlib
import json
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

from gsheet_desktop.auth import (
    AUTH_URL, TOKEN_URL, AuthError, Tokens, build_auth_url, email_from_id_token,
    exchange_code, make_pkce, parse_redirect, refresh_tokens,
    RedirectReceiver, run_login_flow,
)
from gsheet_desktop.config import Config


# 외부 계정 없이도 로그인 응답을 재현할 수 있도록 가짜 데이터를 만든다.
def fake_jwt(payload: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{enc({'alg': 'RS256'})}.{enc(payload)}.sig"

class FakePost:
    def __init__(self, response): self.response, self.calls = response, []
    def __call__(self, url, fields):
        self.calls.append((url, fields)); return self.response

class PkceTest(unittest.TestCase):
    def test_challenge_is_sha256_of_verifier(self):
        verifier, challenge = make_pkce()
        self.assertTrue(43 <= len(verifier) <= 128)
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, expected)
    def test_each_call_differs(self):
        self.assertNotEqual(make_pkce()[0], make_pkce()[0])

class BuildAuthUrlTest(unittest.TestCase):
    def test_query(self):
        url = build_auth_url("cid", "http://127.0.0.1:5000", "st", "ch")
        parts = urllib.parse.urlsplit(url)
        self.assertEqual(f"{parts.scheme}://{parts.netloc}{parts.path}", AUTH_URL)
        self.assertEqual(dict(urllib.parse.parse_qsl(parts.query)), {
            "client_id": "cid", "redirect_uri": "http://127.0.0.1:5000", "response_type": "code",
            "scope": "https://www.googleapis.com/auth/spreadsheets openid email",
            "state": "st", "code_challenge": "ch", "code_challenge_method": "S256",
            "access_type": "offline", "prompt": "consent"})

class ParseRedirectTest(unittest.TestCase):
    def test_returns_code(self):
        self.assertEqual(parse_redirect("/?state=st&code=4%2Fabc&scope=x", "st"), "4/abc")
    def test_denied(self):
        with self.assertRaises(AuthError) as cm: parse_redirect("/?error=access_denied&state=st", "st")
        self.assertEqual(cm.exception.kind, "denied")
    def test_other_error(self):
        with self.assertRaises(AuthError) as cm: parse_redirect("/?error=server_error&state=st", "st")
        self.assertEqual(cm.exception.kind, "other")
    def test_state_mismatch(self):
        with self.assertRaises(AuthError) as cm: parse_redirect("/?state=다른값&code=c", "st")
        self.assertEqual(cm.exception.kind, "other")
    def test_missing_code(self):
        with self.assertRaises(AuthError) as cm: parse_redirect("/?state=st", "st")
        self.assertEqual(cm.exception.kind, "other")

class EmailFromIdTokenTest(unittest.TestCase):
    def test_reads_email(self):
        self.assertEqual(email_from_id_token(fake_jwt({"email": "hong@example.kr"})), "hong@example.kr")
    def test_no_email(self):
        with self.assertRaises(AuthError): email_from_id_token(fake_jwt({"sub": "1"}))
    def test_malformed(self):
        for bad in ("", "한조각", "a.b", "a.!!!.c"):
            with self.assertRaises(AuthError): email_from_id_token(bad)

class ExchangeCodeTest(unittest.TestCase):
    def test_exchanges(self):
        post = FakePost({"access_token": "at", "expires_in": 3599, "refresh_token": "rt",
                         "id_token": fake_jwt({"email": "hong@example.kr"})})
        tokens = exchange_code(post, "cid", "sec", "code1", "ver", "http://127.0.0.1:5000", now=1000.0)
        self.assertEqual(tokens, Tokens("at", 4599.0, "rt", "hong@example.kr"))
        self.assertEqual(post.calls, [(TOKEN_URL, {
            "grant_type": "authorization_code", "code": "code1", "client_id": "cid",
            "client_secret": "sec", "redirect_uri": "http://127.0.0.1:5000", "code_verifier": "ver"})])
    def test_missing_refresh_token(self):
        post = FakePost({"access_token": "at", "expires_in": 3599, "id_token": fake_jwt({"email": "a@b.kr"})})
        with self.assertRaises(AuthError) as cm:
            exchange_code(post, "cid", "sec", "c", "v", "http://127.0.0.1:1", now=0.0)
        self.assertEqual(cm.exception.kind, "other")

class RefreshTokensTest(unittest.TestCase):
    def test_refreshes_without_id_token(self):
        post = FakePost({"access_token": "at2", "expires_in": 3599})
        self.assertEqual(refresh_tokens(post, "cid", "sec", "rt", now=2000.0), Tokens("at2", 5599.0, None, None))
        self.assertEqual(post.calls, [(TOKEN_URL, {
            "grant_type": "refresh_token", "refresh_token": "rt", "client_id": "cid", "client_secret": "sec"})])
    def test_reads_email_when_id_token_present(self):
        post = FakePost({"access_token": "at2", "expires_in": 10, "id_token": fake_jwt({"email": "hong@example.kr"})})
        self.assertEqual(refresh_tokens(post, "cid", "sec", "rt", now=0.0).email, "hong@example.kr")

class AuthErrorTest(unittest.TestCase):
    def test_str_has_no_secret_fields(self):
        self.assertEqual((AuthError("network").kind, AuthError("other", "HTTP 500 x").detail), ("network", "HTTP 500 x"))


def get(url):       # 테스트용: 브라우저 대신 주소를 연다
    try:
        with urllib.request.urlopen(url, timeout=3) as r: return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e: return e.code, ""

class RedirectReceiverTest(unittest.TestCase):
    def setUp(self):
        self.receiver = RedirectReceiver(); self.addCleanup(self.receiver.close)
    def test_listens_on_loopback_only(self):
        self.assertRegex(self.receiver.redirect_uri, r"^http://127\.0\.0\.1:\d+$")
    def test_returns_path_and_shows_done_page(self):
        result = {}
        t = threading.Thread(target=lambda: result.update(r=get(self.receiver.redirect_uri + "/?state=s&code=c")))
        t.start()
        path = self.receiver.wait(3, threading.Event()); t.join()
        self.assertEqual(path, "/?state=s&code=c")
        self.assertEqual(result["r"][0], 200)
        self.assertIn("로그인이 끝났습니다", result["r"][1])
    def test_ignores_other_requests(self):
        def browser():
            self.assertEqual(get(self.receiver.redirect_uri + "/favicon.ico")[0], 404)
            get(self.receiver.redirect_uri + "/?error=access_denied&state=s")
        t = threading.Thread(target=browser); t.start()
        self.assertEqual(self.receiver.wait(3, threading.Event()), "/?error=access_denied&state=s"); t.join()
    def test_cancel(self):
        cancel = threading.Event()
        threading.Timer(0.1, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(AuthError) as cm: self.receiver.wait(30, cancel)
        self.assertEqual(cm.exception.kind, "cancelled")
        self.assertLess(time.monotonic() - started, 1.0)
    def test_timeout(self):
        with self.assertRaises(AuthError) as cm: self.receiver.wait(0.3, threading.Event())
        self.assertEqual(cm.exception.kind, "timeout")

CFG = Config("sid", "cid", "sec", "시트1", "명단", "알림")

class RunLoginFlowTest(unittest.TestCase):
    def test_full_flow(self):
        seen = {}
        def browser(url):       # 사용자가 구글에서 허용을 누른 것을 흉내 낸다
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)); seen.update(q)
            threading.Thread(target=get, args=(f"{q['redirect_uri']}/?state={q['state']}&code=thecode",)).start()
        post = FakePost({"access_token": "at", "expires_in": 3599, "refresh_token": "rt",
                         "id_token": fake_jwt({"email": "hong@example.kr"})})
        tokens = run_login_flow(CFG, threading.Event(), open_browser=browser, http_post=post, timeout_seconds=3)
        self.assertEqual((tokens.refresh_token, tokens.email), ("rt", "hong@example.kr"))
        fields = post.calls[0][1]
        self.assertEqual((fields["code"], fields["redirect_uri"]), ("thecode", seen["redirect_uri"]))
        # 보낸 challenge가 교환 때 쓴 verifier와 짝이 맞는다
        expected = base64.urlsafe_b64encode(hashlib.sha256(fields["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(seen["code_challenge"], expected)
    def test_denied_closes_receiver(self):
        seen = {}
        def browser(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)); seen.update(q)
            threading.Thread(target=get, args=(f"{q['redirect_uri']}/?error=access_denied&state={q['state']}",)).start()
        with self.assertRaises(AuthError) as cm:
            run_login_flow(CFG, threading.Event(), open_browser=browser, http_post=FakePost({}), timeout_seconds=3)
        self.assertEqual(cm.exception.kind, "denied")
        with self.assertRaises(urllib.error.URLError):      # 임시 주소가 닫혔다
            urllib.request.urlopen(seen["redirect_uri"] + "/", timeout=1)
