import os
import threading
import time
import unittest
from datetime import datetime

# 별도의 실제 창을 띄우지 않고 Qt의 신호 전달과 화면 상태를 검사한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gsheet_desktop.alerts import Alert
from gsheet_desktop.auth import AuthError
from gsheet_desktop.board import Server, Snapshot
from gsheet_desktop.config import Config
from gsheet_desktop.poller import (
    Poller, error_message, fetch_snapshot, next_delay, retry_delay, waited, woke,
)
from gsheet_desktop.sheets import SheetsError, batch_get_url


def wait_for(condition, ms=2000):          # 작업 스레드의 결과가 화면 스레드로 넘어올 때까지 이벤트 루프를 돌린다
    deadline = time.monotonic() + ms / 1000
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(10)
    return condition()

CFG = Config("SID", "cid", "sec", "시트1", "명단", "알림")
SNAP = Snapshot((), "홍길동", datetime(2026, 12, 17, 14, 32))

class WakeTest(unittest.TestCase):
    def test_waited_uses_the_larger_clock(self):
        self.assertEqual(waited(100.0, 130.0, 5000.0, 5630.0), 630.0)      # macOS: monotonic은 절전 중 멈춘다
        self.assertEqual(waited(100.0, 730.0, 5000.0, 4000.0), 630.0)      # 시각을 뒤로 고친 경우

    def test_woke(self):
        self.assertEqual([woke(30, a) for a in (31, 90, 91, 4000)], [False, False, True, True])
        self.assertTrue(woke(300, 361)); self.assertFalse(woke(300, 360))
    def test_retry_delay(self):
        self.assertEqual(retry_delay(30, 0, None), 30)
        self.assertEqual(retry_delay(30, 2, None), 120)
        self.assertEqual(retry_delay(30, 1, 5.0), 10)
        self.assertEqual(retry_delay(30, 3, 59.0), 10)
        self.assertEqual(retry_delay(30, 1, 60.0), 60)
        self.assertEqual(retry_delay(30, 0, 5.0), 30)


class NextDelayTest(unittest.TestCase):
    def test_backoff(self):
        self.assertEqual([next_delay(30, n) for n in range(6)], [30, 60, 120, 300, 300, 300])
    def test_never_shorter_than_base(self):
        self.assertEqual([next_delay(90, n) for n in range(3)], [90, 90, 120])

class ErrorMessageTest(unittest.TestCase):
    def test_messages(self):
        cases = [
            (SheetsError("network"), "구글에 연결할 수 없습니다. 네트워크를 확인해 주세요."),
            (AuthError("network"), "구글에 연결할 수 없습니다. 네트워크를 확인해 주세요."),
            (SheetsError("forbidden", "x"), "이 시트를 볼 권한이 없습니다. 시트 공유 설정을 확인해 주세요. (x)"),
            (SheetsError("forbidden"), "이 시트를 볼 권한이 없습니다. 시트 공유 설정을 확인해 주세요."),
            (SheetsError("not_found"), "시트를 찾을 수 없습니다. config.json의 spreadsheet_id를 확인해 주세요."),
            (SheetsError("bad_range", "Unable to parse range: '명단'!A2:B"),
             "시트에서 탭을 찾을 수 없습니다. config.json의 탭 이름을 확인해 주세요. (Unable to parse range: '명단'!A2:B)"),
            (SheetsError("bad_range"), "시트에서 탭을 찾을 수 없습니다. config.json의 탭 이름을 확인해 주세요."),
            (SheetsError("rate_limited"), "구글 요청 한도를 넘었습니다. 잠시 뒤 다시 시도합니다."),
            (SheetsError("auth"), "로그인이 유효하지 않습니다. 다시 로그인해 주세요."),
            (AuthError("invalid_grant"), "로그인이 유효하지 않습니다. 다시 로그인해 주세요."),
            (SheetsError("other", "HTTP 500"), "시트를 읽지 못했습니다: HTTP 500"),
            (SheetsError("other"), "시트를 읽지 못했습니다."),
            (ValueError("내부 오류"), "시트를 읽지 못했습니다."),
        ]
        for error, message in cases:
            self.assertEqual(error_message(error), message, repr(error))

class FetchSnapshotTest(unittest.TestCase):
    def test_one_request_three_ranges(self):
        row = ["2026-12-17 14:30:00", "확인요청", "DEV-01", "김철수", "홍길동", "-", "aaaa1111", "-"]
        calls = []
        def http_get(url, headers):
            calls.append((url, headers))
            return {"valueRanges": [{"values": [["DEV-01", "사용 중", "홍길동", "2026-12-17 09:10:00"]]},
                                    {"values": [["hong@example.kr", "홍길동"]]}, {"values": [row]}]}
        now = datetime(2026, 12, 17, 14, 32)
        snap = fetch_snapshot(CFG, "TOKEN", "hong@example.kr", http_get, now)
        self.assertEqual(snap, Snapshot((Server(2, "DEV-01", "사용 중", "홍길동", "2026-12-17 09:10:00", ""),),
                                        "홍길동", now, (Alert(*row),)))
        self.assertEqual(calls, [(batch_get_url("SID", ["'시트1'!A2:E", "'명단'!A2:B", "'알림'!A2:H"]),
                                  {"Authorization": "Bearer TOKEN"})])

class PollerTest(unittest.TestCase):       # setUpClass에서 QApplication 준비
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, fetch, interval=0.05):
        self.poller = Poller(fetch, interval_seconds=interval)
        self.snaps, self.failures = [], []
        self.poller.snapshot_ready.connect(self.snaps.append)
        self.poller.failed.connect(self.failures.append)
        self.addCleanup(self.poller.shutdown)
        return self.poller

    def test_fetches_immediately_and_repeats(self):
        p = self.make(lambda: SNAP); p.start()
        self.assertTrue(wait_for(lambda: len(self.snaps) >= 3))
        self.assertEqual(self.snaps[0], SNAP)

    def test_failure_emits_message_and_keeps_running(self):
        results = [SheetsError("network"), SNAP]
        def fetch():
            r = results.pop(0) if results else SNAP
            if isinstance(r, Exception): raise r
            return r
        p = self.make(fetch, interval=30); p.start()
        self.assertTrue(wait_for(lambda: self.failures == ["구글에 연결할 수 없습니다. 네트워크를 확인해 주세요."]))
        self.assertEqual(self.snaps, [])          # 실패 뒤에는 60초를 기다리는 중이다
        p.refresh_now()
        self.assertTrue(wait_for(lambda: self.snaps == [SNAP]))

    def test_set_interval_applies_immediately(self):
        p = self.make(lambda: SNAP, interval=30); p.start()
        self.assertTrue(wait_for(lambda: len(self.snaps) == 1))
        p.set_interval(0.05)
        self.assertTrue(wait_for(lambda: len(self.snaps) >= 4))

    def test_stop_discards_late_result(self):
        release = threading.Event()
        def fetch():
            release.wait(2); return SNAP
        p = self.make(fetch); p.start(); QTest.qWait(50)
        p.stop(); release.set(); QTest.qWait(200)
        self.assertEqual((self.snaps, self.failures), ([], []))
        self.assertFalse(p.is_running())

    def test_restart_after_stop(self):
        calls = []
        p = self.make(lambda: calls.append(1) or SNAP, interval=30)
        p.start(); self.assertTrue(wait_for(lambda: len(self.snaps) == 1))
        p.stop(); p.start()
        self.assertTrue(wait_for(lambda: len(self.snaps) == 2))
        QTest.qWait(100); self.assertEqual(len(calls), 2)      # 스레드가 겹쳐 돌지 않는다

    def test_start_twice_is_one_loop(self):
        calls = []
        p = self.make(lambda: calls.append(1) or SNAP, interval=30)
        p.start(); p.start()
        self.assertTrue(wait_for(lambda: len(self.snaps) == 1)); QTest.qWait(100)
        self.assertEqual(len(calls), 1)

    def test_refresh_now_when_stopped_does_nothing(self):
        calls = []
        p = self.make(lambda: calls.append(1) or SNAP); p.refresh_now(); QTest.qWait(100)
        self.assertEqual(calls, [])
