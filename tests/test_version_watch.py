import os
import threading
import time
import unittest
from datetime import datetime
from unittest.mock import Mock, call, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gsheet_desktop import app as desktop
from gsheet_desktop.account import Account
from gsheet_desktop.auth import AuthError, Tokens
from gsheet_desktop.config import Config
from gsheet_desktop.poller import fetch_snapshot
from gsheet_desktop.settings import Settings
from gsheet_desktop.sheets import SheetsError, batch_get_url
from gsheet_desktop.token_store import MemoryTokenStore, StoredLogin
from gsheet_desktop.version import VersionResult, VersionStatus
from gsheet_desktop.version_watch import VersionWatch, fetch_version


CFG = Config("sid", "cid", "secret")


def wait_for(condition):
    deadline = time.monotonic() + 2
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(10)
    return condition()


class VersionReadTest(unittest.TestCase):
    def test_board_and_version_are_separate_requests(self):
        http = Mock(side_effect=[
            {"valueRanges": [{}, {}, {}]},
            {"valueRanges": [{"values": [["현재버전", "1.1.0"]]}]},
        ])
        fetch_snapshot(CFG, "token", "hong@example.com", http, datetime.now())
        self.assertEqual(fetch_version(CFG, "token", http), "1.1.0")
        headers = {"Authorization": "Bearer token"}
        self.assertEqual(http.call_args_list, [
            call(batch_get_url("sid", ["'시트1'!A2:E", "'명단'!A2:B", "'알림'!A2:H"]), headers),
            call(batch_get_url("sid", ["'데스크탑 앱'!A1:B"]), headers),
        ])

    def test_missing_token_skips_request_and_tab_override_is_quoted(self):
        config = Config("sid", "cid", "secret", app_tab="앱'정보")
        http = Mock(return_value={"valueRanges": [{}]})
        self.assertIsNone(fetch_version(config, None, http))
        http.assert_not_called()
        self.assertEqual(fetch_version(config, "t", http), "")
        self.assertEqual(http.call_args.args[0], batch_get_url("sid", ["'앱''정보'!A1:B"]))


class VersionWatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # 시트에 넣은 예시 버전의 비교 결과가 다음 배포 때 바뀌지 않도록 한다.
        self.enterContext(patch("gsheet_desktop.version_watch.__version__", "1.0.0"))

    @patch("gsheet_desktop.version_watch.__version__", "1.0.0-beta.1")
    def test_beta_notices_keep_spelling_and_skip_equivalent_versions(self):
        values = iter(["1.0-beta.1", " V1.0.0-Beta.2 ", "1-beta.02", "1.0.0-RC.1", "1.0.0"])
        watch = self.watch(lambda: next(values, None), interval_seconds=0.01)
        watch.start()
        self.assertTrue(wait_for(lambda: watch.latest == "1.0.0"))
        self.assertEqual(self.found, ["1.0.0-Beta.2", "1.0.0-RC.1", "1.0.0"])

    def watch(self, fetch, **kwargs):
        watch = VersionWatch(fetch, **kwargs)
        self.addCleanup(watch.shutdown)
        self.found = []
        watch.found.connect(self.found.append)
        return watch

    def test_immediate_then_hourly_on_worker(self):
        threads = []
        watch = self.watch(lambda: threads.append(threading.get_ident()) or "v1.1.0")
        self.assertEqual(watch._interval, 3600)
        watch.start()
        watch.start()
        self.assertTrue(wait_for(lambda: self.found == ["1.1.0"]))
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], threading.get_ident())

    def test_manual_check_runs_once_without_waking_automatic_worker(self):
        auto = Mock(return_value="1.0")
        watch = self.watch(auto)
        watch.start()
        self.assertTrue(wait_for(lambda: watch.result == VersionResult(VersionStatus.CURRENT)))
        completed = Mock()
        watch.checked.connect(completed)
        started, release = threading.Event(), threading.Event()
        threads = []

        def manual():
            threads.append(threading.get_ident())
            started.set()
            release.wait(2)
            return "v1.1.0"

        watch.check_now(manual)
        self.assertTrue(started.wait(2))
        watch.check_now(manual)
        self.assertTrue(watch.checking)
        release.set()
        self.assertTrue(wait_for(lambda: not watch.checking))
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], threading.get_ident())
        auto.assert_called_once()
        completed.assert_called_once_with(VersionResult(VersionStatus.NEW, "1.1.0"), True)
        self.assertEqual(watch.latest, "1.1.0")
        self.assertEqual(self.found, [])

        # 다음 자동 확인은 수동으로 알린 버전의 표기가 달라도 반복 안내하지 않는다.
        watch.stop()
        auto.return_value = "1.1"
        watch.start()
        self.assertTrue(wait_for(lambda: completed.call_count == 2))
        self.assertEqual(self.found, [])
        self.assertEqual(watch.result, VersionResult(VersionStatus.NEW, "1.1"))

    def test_only_manual_failures_are_shown_and_do_not_replace_success(self):
        watch = self.watch(lambda: "0.9")
        watch.start()
        self.assertTrue(wait_for(lambda: watch.result == VersionResult(VersionStatus.CURRENT)))
        checked = Mock()
        watch.checked.connect(checked)
        for value in (None, "", "bad", SheetsError("bad_range"), SheetsError("auth"), OSError()):
            with self.subTest(value=value):
                fetch = Mock(side_effect=[value, value])
                watch._read(watch._cancel, fetch, False)
                checked.assert_not_called()
                watch.check_now(fetch)
                self.assertTrue(wait_for(lambda: not watch.checking))
                checked.assert_called_once_with(VersionResult(VersionStatus.FAILED), True)
                checked.reset_mock()
                self.assertEqual(watch.result, VersionResult(VersionStatus.CURRENT))

    def test_manual_result_after_logout_is_discarded(self):
        watch = self.watch(lambda: None)
        checked = Mock()
        watch.checked.connect(checked)
        watch.start()
        release = threading.Event()
        watch.check_now(lambda: release.wait(2) and "2.0")
        watch.stop()
        release.set()
        watch.shutdown()
        self.app.processEvents()
        self.assertFalse(watch.checking)
        self.assertIsNone(watch.result)
        checked.assert_not_called()

    def test_automatic_uses_cached_token_manual_refreshes_and_handles_expiry(self):
        # 현황 조회를 멈춰 토큰 갱신이 수동 확인에서만 일어나는지 구분한다.
        store = MemoryTokenStore()
        store.save(StoredLogin("refresh", "hong@example.com"))
        self.enterContext(patch.object(desktop, "KeyringTokenStore", return_value=store))
        self.enterContext(patch.object(desktop, "system_autostart", return_value=None))
        self.enterContext(patch.object(desktop, "Poller"))
        refresh = self.enterContext(patch.object(desktop, "refresh_tokens", side_effect=[
            Tokens("cached", 0, None, None), Tokens("renewed", 0, None, None), AuthError("invalid_grant"),
        ]))
        fetch = self.enterContext(patch.object(desktop, "fetch_version", side_effect=["1.0", "0.9"]))
        window = desktop.MainWindow()
        self.addCleanup(window.close)
        window.show()
        account = desktop._connect_account(self.app, window, Mock(), CFG, Mock(), Settings())
        self.addCleanup(account.shutdown)
        self.addCleanup(account.sign_out)
        account.restore()
        self.assertTrue(wait_for(lambda: fetch.call_count == 1))
        self.assertEqual(refresh.call_count, 1)
        fetch.assert_called_once_with(CFG, "cached", desktop.get_json)
        window.settings_requested.emit()
        dialog = window.findChild(desktop.SettingsDialog)
        self.assertTrue(wait_for(lambda: dialog.result_label.text() == "최신 버전입니다."))
        dialog.check_button.click()
        self.assertTrue(wait_for(dialog.check_button.isEnabled))
        self.assertEqual(refresh.call_count, 2)
        fetch.assert_called_with(CFG, "renewed", desktop.get_json)
        dialog.check_button.click()
        self.assertTrue(wait_for(lambda: account.state() == "signed_out"))
        self.assertTrue(window.login_view.login_button.isVisible())
        self.assertEqual(refresh.call_count, 3)
        self.assertEqual(fetch.call_count, 2)

    def test_errors_are_silent_and_only_higher_versions_are_announced(self):
        values = iter([SheetsError("bad_range"), SheetsError("forbidden"), SheetsError("auth"),
                       OSError("network"), None, "bad", "1.0", "0.9", "v1.1.0",
                       "V1.1", "1.1.0", "1.0.1", "1.2"])
        def fetch():
            value = next(values, None)
            if isinstance(value, Exception):
                raise value
            return value

        watch = self.watch(fetch, interval_seconds=0.01, retry_seconds=0.01)
        watch.start()
        self.assertTrue(wait_for(lambda: watch.latest == "1.2"))
        self.assertEqual(self.found, ["1.1.0", "1.2"])

    def test_failure_retries_in_five_minutes_then_returns_to_hourly(self):
        # 실제로 한 시간을 기다리지 않고 작업 루프가 요청한 대기 시간을 순서대로 기록한다.
        for error in (SheetsError("auth"), SheetsError("bad_range"), OSError("network")):
            with self.subTest(error=error):
                fetch = Mock(side_effect=[error, "1.1.0", "1.0.0"])
                watch = self.watch(fetch)
                cancel = threading.Event()
                with patch.object(cancel, "wait", side_effect=[False, False, True]) as wait:
                    watch._run(cancel)
                self.assertEqual(wait.call_args_list, [call(300), call(3600), call(3600)])
                self.assertEqual(fetch.call_count, 3)

    def test_missing_token_retries_but_successful_empty_reads_wait_an_hour(self):
        tokens = iter([None, "fresh", "fresh", "fresh"])
        http = Mock(side_effect=[
            {"valueRanges": [{}]},
            {"valueRanges": [{"values": [["다른 항목", "1.1"]]}]},
            {"valueRanges": [{"values": [["현재버전", "1.1.0"]]}]},
        ])
        watch = self.watch(lambda: fetch_version(CFG, next(tokens), http))
        cancel = threading.Event()
        with patch.object(cancel, "wait", side_effect=[False, False, False, True]) as wait:
            watch._run(cancel)
        self.assertEqual(wait.call_args_list, [call(300), call(3600), call(3600), call(3600)])
        self.assertEqual(http.call_count, 3)

    def test_retry_uses_token_refreshed_by_board_after_sleep(self):
        store = MemoryTokenStore()
        store.save(StoredLogin("refresh", "hong@example.com"))
        clock = Mock(return_value=1000)
        refresh = Mock(side_effect=[Tokens("old", 4600, None, None), Tokens("new", 9000, None, None)])
        account = Account(store, Mock(), refresh, clock)
        self.addCleanup(account.shutdown)
        account.restore()
        self.assertTrue(wait_for(lambda: account.state() == "signed_in"))

        # 절전 중 토큰이 만료되고 현황 조회보다 버전 확인이 먼저 실행되는 순서다.
        clock.return_value = 4700
        expired = threading.Event()

        def http(url, headers):
            if headers["Authorization"] == "Bearer old":
                expired.set()
                raise SheetsError("auth")
            return {"valueRanges": [{"values": [["현재버전", "1.1.0"]]}]}

        watch = self.watch(lambda: fetch_version(CFG, account.cached_access_token(), http),
                           retry_seconds=0.01)
        watch.start()
        self.assertTrue(expired.wait(2))
        self.assertEqual(refresh.call_count, 1)
        self.assertEqual(account.state(), "signed_in")
        self.assertEqual(account.access_token(), "new")
        self.assertTrue(wait_for(lambda: self.found == ["1.1.0"]))
        self.assertEqual(refresh.call_count, 2)

    def test_missing_version_tab_does_not_affect_board_or_login(self):
        # 실제 두 작업 스레드를 쓰되 서버 응답과 저장된 로그인은 메모리에서 제공한다.
        missing_tab = threading.Event()
        def http(url, headers):
            if url == batch_get_url("sid", ["'데스크탑 앱'!A1:B"]):
                missing_tab.set()
                raise SheetsError("bad_range")
            return {"valueRanges": [{"values": [["서버 A", "사용 가능"]]}, {}, {}]}

        tokens = MemoryTokenStore()
        tokens.save(StoredLogin("refresh", "hong@example.com"))
        self.enterContext(patch.object(desktop, "KeyringTokenStore", return_value=tokens))
        self.enterContext(patch.object(desktop, "get_json", side_effect=http))
        login = Tokens("access", time.time() + 3600, None, None)
        refresh = self.enterContext(patch.object(desktop, "refresh_tokens", return_value=login))
        window = desktop.MainWindow()
        self.addCleanup(window.close)
        notifier = Mock()
        account = desktop._connect_account(self.app, window, notifier, CFG, Mock(), Settings())
        self.addCleanup(account.sign_out)
        account.restore()
        self.assertTrue(wait_for(lambda: missing_tab.is_set() and window.server_table.rowCount() == 1))
        self.assertEqual(window.server_table.item(0, 0).text(), "서버 A")
        self.assertTrue(window.connection_label.isHidden())
        self.assertEqual(account.state(), "signed_in")
        refresh.assert_called_once()
        notifier.info.assert_not_called()
        notifier.os_only.assert_not_called()

    def test_logout_ignores_late_response_and_relogin_remembers_last_version(self):
        started, release = threading.Event(), threading.Event()
        fetch = Mock(side_effect=["1.1", "1.1.0", "1.2"])
        def delayed():
            result = fetch()
            if result == "1.2":
                started.set()
                release.wait(2)
            return result

        watch = self.watch(delayed)
        watch.start()
        self.assertTrue(wait_for(lambda: self.found == ["1.1"]))
        watch.stop()
        watch.start()
        self.assertTrue(wait_for(lambda: fetch.call_count == 2))
        QTest.qWait(20)
        watch.stop()
        watch.start()
        self.assertTrue(started.wait(2))
        watch.stop()
        release.set()
        watch.shutdown()
        self.app.processEvents()
        self.assertEqual(self.found, ["1.1"])
