import os
import time
import unittest

# 별도의 실제 창을 띄우지 않고 Qt의 신호 전달과 화면 상태를 검사한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gsheet_desktop.account import Account, restore_delay
from gsheet_desktop.auth import AuthError, Tokens
from gsheet_desktop.token_store import MemoryTokenStore, StoredLogin


def wait_for(condition, ms=2000):          # 작업 스레드의 결과가 화면 스레드로 넘어올 때까지 이벤트 루프를 돌린다
    deadline = time.monotonic() + ms / 1000
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(10)
    return condition()

LOGIN = StoredLogin("rt", "hong@example.kr")

class AccountTest(unittest.TestCase):      # setUpClass에서 QApplication 준비
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, login_flow=None, refresher=None, stored=None, now=1000.0):
        self.store = MemoryTokenStore()
        if stored: self.store.save(stored)
        self.now = now
        self.account = Account(self.store, login_flow or (lambda cancel: self.fail("불리면 안 됨")),
                               refresher or (lambda rt: self.fail("불리면 안 됨")), clock=lambda: self.now)
        self.states, self.failures = [], []
        self.account.state_changed.connect(self.states.append)
        self.account.failed.connect(self.failures.append)
        self.addCleanup(self.account.shutdown)
        return self.account

    def test_restore_delay(self):
        self.assertEqual([restore_delay(n) for n in (0, 5, 6, 20)], [10, 10, 60, 60])

    def test_restore_without_stored_login(self):
        a = self.make(); a.restore()
        self.assertEqual((a.state(), self.states), ("signed_out", []))

    def test_cached_token_is_ready_when_signed_in_is_emitted(self):
        for restore in (False, True):
            with self.subTest(restore=restore):
                account = self.make(
                    login_flow=lambda cancel: Tokens("new", 4600, "rt", LOGIN.email),
                    refresher=lambda rt: Tokens("restored", 4600, None, None),
                    stored=LOGIN if restore else None,
                )
                # 버전 조회가 시작되는 바로 그 신호에서 첫 현황 조회 없이 확인한다.
                seen = []

                def on_state(state):
                    if state == "signed_in":
                        seen.append(account.cached_access_token())

                account.state_changed.connect(on_state)
                if restore:
                    account.restore()
                else:
                    account.sign_in()
                self.assertTrue(wait_for(lambda: bool(seen)))
                self.assertEqual(seen, ["restored" if restore else "new"])

    def test_cached_token_never_refreshes_or_expires_login(self):
        calls = []
        def refresh(token):
            calls.append(token)
            if len(calls) > 1:
                raise AuthError("invalid_grant")
            return Tokens("at", 1100, None, None)

        account = self.make(refresher=refresh, stored=LOGIN)
        self.assertIsNone(account.cached_access_token())
        account.restore()
        self.assertTrue(wait_for(lambda: account.state() == "signed_in"))
        self.now = 1101
        self.assertEqual(account.cached_access_token(), "at")
        self.assertEqual(calls, ["rt"])
        self.assertEqual(account.state(), "signed_in")
        account.sign_out()
        self.assertIsNone(account.cached_access_token())

    def test_restore_success(self):
        a = self.make(refresher=lambda rt: Tokens("at", 4600.0, None, None), stored=LOGIN); a.restore()
        self.assertTrue(wait_for(lambda: a.state() == "signed_in"))
        self.assertEqual(self.states, ["restoring", "signed_in"])
        self.assertEqual((a.email(), a.access_token()), ("hong@example.kr", "at"))

    def test_restore_invalid_grant_clears_store(self):
        def refresher(rt): raise AuthError("invalid_grant")
        a = self.make(refresher=refresher, stored=LOGIN); a.restore()
        self.assertTrue(wait_for(lambda: self.states[-1:] == ["signed_out"]))
        self.assertIsNone(self.store.load())
        self.assertEqual(self.failures, ["로그인 정보가 만료되었습니다. 다시 로그인해 주세요."])

    def test_restore_network_error_keeps_store(self):
        def refresher(rt): raise AuthError("network")
        a = self.make(refresher=refresher, stored=LOGIN); a.restore()
        self.assertTrue(wait_for(lambda: a.state() == "offline"))
        self.assertEqual(self.store.load(), LOGIN)
        self.assertEqual(a.email(), "hong@example.kr")
        self.assertEqual(self.failures, ["구글에 연결할 수 없습니다. 네트워크를 확인해 주세요."])

    def test_restore_again_from_offline(self):
        results = [AuthError("network"), Tokens("at", 4600.0, None, None)]
        def refresher(rt):
            r = results.pop(0)
            if isinstance(r, Exception): raise r
            return r
        a = self.make(refresher=refresher, stored=LOGIN); a.restore()
        self.assertTrue(wait_for(lambda: a.state() == "offline"))
        a.restore()
        self.assertTrue(wait_for(lambda: a.state() == "signed_in"))

    def test_sign_in_success_saves(self):
        a = self.make(login_flow=lambda cancel: Tokens("at", 4600.0, "rt2", "kim@example.kr")); a.sign_in()
        self.assertTrue(wait_for(lambda: a.state() == "signed_in"))
        self.assertEqual(self.states, ["signing_in", "signed_in"])
        self.assertEqual(self.store.load(), StoredLogin("rt2", "kim@example.kr"))
        self.assertEqual(a.email(), "kim@example.kr")

    def test_cancel_returns_quietly(self):
        def flow(cancel):
            cancel.wait(5); raise AuthError("cancelled")
        a = self.make(login_flow=flow); a.sign_in()
        self.assertTrue(wait_for(lambda: a.state() == "signing_in"))
        a.cancel()
        self.assertTrue(wait_for(lambda: a.state() == "signed_out"))
        self.assertEqual(self.failures, [])

    def test_sign_in_failure_messages(self):
        cases = {"denied": "구글 로그인에서 권한을 허용하지 않았습니다.",
                 "timeout": "5분 안에 로그인이 끝나지 않았습니다. 다시 시도해 주세요.",
                 "network": "구글에 연결할 수 없습니다. 네트워크를 확인해 주세요."}
        for kind, message in cases.items():
            def flow(cancel, kind=kind): raise AuthError(kind)
            a = self.make(login_flow=flow); a.sign_in()
            self.assertTrue(wait_for(lambda: self.failures == [message]), kind)
            self.assertEqual(a.state(), "signed_out")

    def test_sign_in_other_failure_shows_detail(self):
        def flow(cancel): raise AuthError("other", "HTTP 500 server_error")
        a = self.make(login_flow=flow); a.sign_in()
        self.assertTrue(wait_for(lambda: self.failures == ["로그인에 실패했습니다: HTTP 500 server_error"]))

    def test_sign_in_other_failure_without_detail(self):
        def flow(cancel): raise AuthError("other")
        a = self.make(login_flow=flow); a.sign_in()
        self.assertTrue(wait_for(lambda: self.failures == ["로그인에 실패했습니다."]))

    def test_sign_in_ignored_while_busy(self):
        calls = []
        def flow(cancel):
            calls.append(1); cancel.wait(5); raise AuthError("cancelled")
        a = self.make(login_flow=flow); a.sign_in(); a.sign_in()
        self.assertTrue(wait_for(lambda: len(calls) == 1)); QTest.qWait(100)
        self.assertEqual(len(calls), 1)

    def test_sign_out_clears(self):
        a = self.make(refresher=lambda rt: Tokens("at", 4600.0, None, None), stored=LOGIN); a.restore()
        wait_for(lambda: a.state() == "signed_in")
        a.sign_out()
        self.assertEqual((a.state(), a.email(), self.store.load()), ("signed_out", None, None))
        with self.assertRaises(AuthError): a.access_token()

    def test_access_token_refreshes_near_expiry(self):
        results = [Tokens("at1", 4600.0, None, None), Tokens("at2", 9000.0, None, None)]
        a = self.make(refresher=lambda rt: results.pop(0), stored=LOGIN); a.restore()
        wait_for(lambda: a.state() == "signed_in")
        self.now = 4539.0; self.assertEqual(a.access_token(), "at1")      # 61초 남음
        self.now = 4540.0; self.assertEqual(a.access_token(), "at2")      # 60초 남음 → 갱신
        self.assertEqual(a.access_token(), "at2")                         # 다시 갱신하지 않음

    def test_access_token_invalid_grant_signs_out(self):
        results = [Tokens("at1", 1010.0, None, None), AuthError("invalid_grant")]
        def refresher(rt):
            r = results.pop(0)
            if isinstance(r, Exception): raise r
            return r
        a = self.make(refresher=refresher, stored=LOGIN); a.restore()
        wait_for(lambda: a.state() == "signed_in")
        with self.assertRaises(AuthError): a.access_token()
        self.assertTrue(wait_for(lambda: a.state() == "signed_out"))
        self.assertIsNone(self.store.load())
