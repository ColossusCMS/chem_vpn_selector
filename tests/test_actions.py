import dataclasses
import os
import threading
import time
import unittest
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gsheet_desktop.actions import (
    ActionError, ActionRunner, action_message, finish_use, set_reason, start_use,
    append_alert, request_check, respond_check,
    cancel_reservation, close_reservation, reserve, take_turn,
)
from gsheet_desktop.alerts import Alert
from gsheet_desktop.board import Server
from gsheet_desktop.sheets import SheetsError


def wait_for(condition, ms=2000):          # 작업 스레드의 결과가 화면 스레드로 넘어올 때까지 이벤트 루프를 돌린다
    deadline = time.monotonic() + ms / 1000
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(10)
    return condition()

S = (Server(2, "DEV-01", "사용 가능", "-", "-", ""),
     Server(3, "DEV-02", "사용 중", "홍길동", "2026-12-17 09:10:00", "DB 이관"),
     Server(4, "DEV-03", "사용 중", "김철수", "2026-12-17 13:05:00", ""),
     Server(5, "DUP", "사용 가능", "-", "-", ""), Server(6, "DUP", "사용 가능", "-", "-", ""))
NOW = datetime(2026, 12, 17, 14, 32, 10)
REQ = Alert("2026-12-17 14:30:00", "확인요청", "DEV-03", "홍길동", "김철수", "-", "aaaa1111", "-")

class FakeSheet:
    def __init__(self, servers, after_write=None):
        self.servers, self.after_write, self.writes = tuple(servers), after_write, []
    def read(self): return self.servers
    def write(self, cells, rows, option):
        self.writes.append((cells, rows, option))
        if self.after_write is not None: self.servers = tuple(self.after_write)

def replaced(row, **changes):
    return tuple(dataclasses.replace(s, **changes) if s.row == row else s for s in S)

class StartTest(unittest.TestCase):
    def kind(self, sheet, name):
        with self.assertRaises(ActionError) as cm:
            start_use(sheet.read, sheet.write, name, "김철수", NOW, sleep=lambda s: None)
        return cm.exception.kind
    def test_ok(self):
        sheet = FakeSheet(S, after_write=replaced(2, status="사용 중", user="김철수", started="2026-12-17 14:32:10"))
        sleeps = []
        start_use(sheet.read, sheet.write, "DEV-01", "김철수", NOW, sleep=sleeps.append)
        self.assertEqual(sheet.writes, [("B2:D2", [["사용 중", "김철수", "2026-12-17 14:32:10"]], "USER_ENTERED")])
        self.assertEqual(sleeps, [2])
    def test_not_free(self):
        sheet = FakeSheet(S); self.assertEqual((self.kind(sheet, "DEV-02"), sheet.writes), ("changed", []))
    def test_duplicate(self):
        sheet = FakeSheet(S); self.assertEqual((self.kind(sheet, "DUP"), sheet.writes), ("duplicate", []))
    def test_not_found(self):
        sheet = FakeSheet(S); self.assertEqual((self.kind(sheet, "없는 서버"), sheet.writes), ("not_found", []))
    def test_taken_by_someone_else(self):
        sheet = FakeSheet(S, after_write=replaced(2, status="사용 중", user="홍길동", started="2026-12-17 14:32:11"))
        self.assertEqual(self.kind(sheet, "DEV-01"), "taken")
        self.assertEqual(len(sheet.writes), 1)

class FinishTest(unittest.TestCase):
    def test_ok(self):
        sheet = FakeSheet(S); finish_use(sheet.read, sheet.write, "DEV-03", "김철수")
        self.assertEqual(sheet.writes, [("B4:E4", [["사용 가능", "-", "-", ""]], "USER_ENTERED")])
    def test_not_mine(self):
        for name in ("DEV-01", "DEV-02"):
            sheet = FakeSheet(S)
            with self.assertRaises(ActionError) as cm: finish_use(sheet.read, sheet.write, name, "김철수")
            self.assertEqual((cm.exception.kind, sheet.writes), ("changed", []), name)

class ReasonTest(unittest.TestCase):
    def test_ok(self):
        sheet = FakeSheet(S); set_reason(sheet.read, sheet.write, "DEV-03", "김철수", "  =DB 점검 ~18시  ")
        self.assertEqual(sheet.writes, [("E4", [["=DB 점검 ~18시"]], "RAW")])
        sheet = FakeSheet(S); set_reason(sheet.read, sheet.write, "DEV-03", "김철수", "가" * 250)
        self.assertEqual(sheet.writes[0][1], [["가" * 200]])
    def test_not_mine(self):
        sheet = FakeSheet(S)
        with self.assertRaises(ActionError) as cm: set_reason(sheet.read, sheet.write, "DEV-02", "김철수", "x")
        self.assertEqual((cm.exception.kind, sheet.writes), ("changed", []))

class MessageTest(unittest.TestCase):
    def test_messages(self):
        cases = [
            (ActionError("changed"), "그사이 상태가 바뀌었습니다. 현황을 다시 읽습니다."),
            (ActionError("append_failed"), "알림을 기록하지 못했습니다. 잠시 뒤 다시 시도해 주세요."),
            (ActionError("waiting"), "이미 보낸 확인 요청의 응답을 기다리는 중입니다."),
            (ActionError("answered"), "이미 응답한 확인 요청입니다."),
            (ActionError("reserved"), "이미 예약한 서버입니다."),
            (ActionError("not_reserved"), "취소할 예약이 없습니다."),
            (ActionError("taken"), "다른 사람이 먼저 사용을 시작했습니다."),
            (ActionError("duplicate"), "같은 이름의 서버가 시트에 두 줄 이상 있어 바꿀 수 없습니다. 시트를 확인해 주세요."),
            (ActionError("not_found"), "시트에서 이 서버를 찾을 수 없습니다."),
            (SheetsError("forbidden", "x"), "이 시트를 고칠 권한이 없습니다. 시트 공유 설정(편집자)을 확인해 주세요. (x)"),
            (SheetsError("forbidden"), "이 시트를 고칠 권한이 없습니다. 시트 공유 설정(편집자)을 확인해 주세요."),
            (SheetsError("network"), "구글에 연결할 수 없습니다. 네트워크를 확인해 주세요."),
            (ValueError("내부"), "시트를 읽지 못했습니다."),
        ]
        for error, message in cases:
            self.assertEqual(action_message(error), message, repr(error))

class RunnerTest(unittest.TestCase):          # setUpClass에서 QApplication 준비, wait_for는 test_account와 같다
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self):
        self.runner = ActionRunner(); self.events = []
        self.runner.done.connect(lambda t: self.events.append(("done", t)))
        self.runner.failed.connect(lambda t: self.events.append(("failed", t)))
        self.runner.busy_changed.connect(lambda b: self.events.append(("busy", b)))
        self.addCleanup(self.runner.shutdown)
        return self.runner
    def test_success(self):
        r = self.make()
        self.assertTrue(r.run(lambda: None, "DEV-01: 사용을 시작했습니다"))
        self.assertTrue(wait_for(lambda: self.events[-1:] == [("busy", False)]))
        self.assertEqual(self.events, [("busy", True), ("done", "DEV-01: 사용을 시작했습니다"), ("busy", False)])
    def test_failure_calls_on_failure_first(self):
        r = self.make()
        def job(): raise ActionError("taken")
        r.run(job, "x", on_failure=lambda: self.events.append(("on_failure",)))
        self.assertTrue(wait_for(lambda: self.events[-1:] == [("busy", False)]))
        self.assertEqual(self.events, [("busy", True), ("on_failure",),
                                       ("failed", "다른 사람이 먼저 사용을 시작했습니다."), ("busy", False)])
    def test_one_at_a_time_and_cancel(self):
        r = self.make(); release = threading.Event()
        self.assertTrue(r.run(lambda: release.wait(2), "첫째"))
        self.assertFalse(r.run(lambda: None, "둘째"))
        r.cancel(); self.assertFalse(r.is_busy())
        release.set(); QTest.qWait(200)
        self.assertEqual(self.events, [("busy", True), ("busy", False)])

    def test_enqueue_runs_after_current(self):
        r = self.make(); release = threading.Event(); order = []
        r.run(lambda: (release.wait(2), order.append("첫째")), "첫째 끝")
        r.enqueue(lambda: order.append("둘째"), "둘째 끝")
        self.assertTrue(r.is_busy()); release.set()
        self.assertTrue(wait_for(lambda: self.events[-1:] == [("busy", False)]))
        self.assertEqual(order, ["첫째", "둘째"])
        self.assertEqual(self.events, [("busy", True), ("done", "첫째 끝"), ("done", "둘째 끝"), ("busy", False)])


class FakeAlerts:
    def __init__(self, alerts=(), lose=0):
        self.alerts, self.lose, self.appended = list(alerts), lose, []
    def read(self): return tuple(self.alerts)
    def append(self, row):
        self.appended.append(row)
        if self.lose > 0: self.lose -= 1
        else: self.alerts.append(Alert(*row))

ROW = ["2026-12-17 14:32:10", "확인요청", "DEV-02", "김철수", "홍길동", "-", "zzzz9999", "-"]

class AppendAlertTest(unittest.TestCase):
    def test_ok(self):
        log, sleeps = FakeAlerts(), []
        append_alert(log.read, log.append, ROW, sleep=sleeps.append)
        self.assertEqual((log.appended, sleeps), ([ROW], [1]))
    def test_retries_when_missing(self):
        log = FakeAlerts(lose=2); append_alert(log.read, log.append, ROW, sleep=lambda s: None)
        self.assertEqual(log.appended, [ROW, ROW, ROW])
    def test_gives_up_after_three(self):
        log = FakeAlerts(lose=9)
        with self.assertRaises(ActionError) as cm: append_alert(log.read, log.append, ROW, sleep=lambda s: None)
        self.assertEqual((cm.exception.kind, len(log.appended)), ("append_failed", 3))

class RequestCheckTest(unittest.TestCase):
    def call(self, sheet, log, name):
        request_check(sheet.read, log.read, log.append, name, "김철수", NOW, "zzzz9999", sleep=lambda s: None)
    def test_ok(self):
        sheet, log = FakeSheet(S), FakeAlerts(); self.call(sheet, log, "DEV-02")
        self.assertEqual((log.appended, sheet.writes), ([ROW], []))
    def test_not_someone_elses(self):
        for name in ("DEV-01", "DEV-03"):                     # 사용 가능 / 내 것
            sheet, log = FakeSheet(S), FakeAlerts()
            with self.assertRaises(ActionError) as cm: self.call(sheet, log, name)
            self.assertEqual((cm.exception.kind, log.appended), ("changed", []), name)
    def test_already_waiting(self):
        waiting = Alert("2026-12-17 14:30:00", "확인요청", "DEV-02", "김철수", "홍길동", "-", "aaaa1111", "-")
        sheet, log = FakeSheet(S), FakeAlerts([waiting])
        with self.assertRaises(ActionError) as cm: self.call(sheet, log, "DEV-02")
        self.assertEqual((cm.exception.kind, log.appended), ("waiting", []))

class RespondCheckTest(unittest.TestCase):
    def call(self, sheet, log, reply):
        respond_check(sheet.read, sheet.write, log.read, log.append, REQ, "김철수", reply, NOW, "zzzz9999", sleep=lambda s: None)
    def test_still_using(self):
        sheet, log = FakeSheet(S), FakeAlerts([REQ]); self.call(sheet, log, "계속 사용 중")
        self.assertEqual(sheet.writes, [])
        self.assertEqual(log.appended, [["2026-12-17 14:32:10", "확인응답", "DEV-03", "김철수", "홍길동", "계속 사용 중", "zzzz9999", "aaaa1111"]])
    def test_done_finishes_first(self):
        sheet, log = FakeSheet(S), FakeAlerts([REQ]); self.call(sheet, log, "사용 종료")
        self.assertEqual(sheet.writes, [("B4:E4", [["사용 가능", "-", "-", ""]], "USER_ENTERED")])
        self.assertEqual(log.appended[0][5:], ["사용 종료", "zzzz9999", "aaaa1111"])
    def test_already_answered(self):
        reply = Alert("2026-12-17 14:31:00", "확인응답", "DEV-03", "김철수", "홍길동", "계속 사용 중", "cccc3333", "aaaa1111")
        sheet, log = FakeSheet(S), FakeAlerts([REQ, reply])
        with self.assertRaises(ActionError) as cm: self.call(sheet, log, "사용 종료")
        self.assertEqual((cm.exception.kind, sheet.writes, log.appended), ("answered", [], []))


R_MINE = Alert("2026-12-17 14:00:00", "예약", "DEV-02", "김철수", "-", "-", "resmine1", "-")
R_FREE = Alert("2026-12-17 14:00:00", "예약", "DEV-01", "김철수", "-", "-", "resfree1", "-")

class ReserveTest(unittest.TestCase):
    def call(self, sheet, log, name):
        reserve(sheet.read, log.read, log.append, name, "김철수", NOW, "zzzz9999", sleep=lambda s: None)
    def test_ok(self):
        sheet, log = FakeSheet(S), FakeAlerts(); self.call(sheet, log, "DEV-02")
        self.assertEqual(log.appended, [["2026-12-17 14:32:10", "예약", "DEV-02", "김철수", "-", "-", "zzzz9999", "-"]])
        self.assertEqual(sheet.writes, [])
    def test_only_someone_elses_busy_server(self):
        for name in ("DEV-01", "DEV-03"):
            sheet, log = FakeSheet(S), FakeAlerts()
            with self.assertRaises(ActionError) as cm: self.call(sheet, log, name)
            self.assertEqual((cm.exception.kind, log.appended), ("changed", []), name)
    def test_already_reserved(self):
        sheet, log = FakeSheet(S), FakeAlerts([R_MINE])
        with self.assertRaises(ActionError) as cm: self.call(sheet, log, "DEV-02")
        self.assertEqual((cm.exception.kind, log.appended), ("reserved", []))

class CancelReservationTest(unittest.TestCase):
    def test_ok(self):
        log = FakeAlerts([R_MINE])
        cancel_reservation(log.read, log.append, "DEV-02", "김철수", NOW, "zzzz9999", sleep=lambda s: None)
        self.assertEqual(log.appended, [["2026-12-17 14:32:10", "예약취소", "DEV-02", "김철수", "-", "-", "zzzz9999", "resmine1"]])
    def test_nothing_to_cancel(self):
        log = FakeAlerts()
        with self.assertRaises(ActionError) as cm:
            cancel_reservation(log.read, log.append, "DEV-02", "김철수", NOW, "zzzz9999", sleep=lambda s: None)
        self.assertEqual((cm.exception.kind, log.appended), ("not_reserved", []))

class CloseReservationTest(unittest.TestCase):
    def test_appends_once(self):
        other = Alert("2026-12-17 14:00:00", "예약", "DEV-02", "박영희", "-", "-", "respark1", "-")
        log = FakeAlerts([other])
        args = (log.read, log.append, other, "김철수", "시간초과", "-", "박영희", NOW)
        close_reservation(*args, "zzzz9999", sleep=lambda s: None)
        self.assertEqual(log.appended, [["2026-12-17 14:32:10", "시간초과", "DEV-02", "김철수", "박영희", "-", "zzzz9999", "respark1"]])
        close_reservation(*args, "yyyy8888", sleep=lambda s: None)                  # 이미 닫혔다
        self.assertEqual(len(log.appended), 1)

class TakeTurnTest(unittest.TestCase):
    def test_starts_then_records(self):
        mine_now = replaced(2, status="사용 중", user="김철수", started="2026-12-17 14:32:10")
        sheet, log = FakeSheet(S, after_write=mine_now), FakeAlerts([R_FREE])
        take_turn(sheet.read, sheet.write, log.read, log.append, R_FREE, "김철수", NOW, "zzzz9999", sleep=lambda s: None)
        self.assertEqual(sheet.writes, [("B2:D2", [["사용 중", "김철수", "2026-12-17 14:32:10"]], "USER_ENTERED")])
        self.assertEqual(log.appended, [["2026-12-17 14:32:10", "차례응답", "DEV-01", "김철수", "-", "사용", "zzzz9999", "resfree1"]])
    def test_taken_keeps_reservation(self):
        taken = replaced(2, status="사용 중", user="홍길동", started="2026-12-17 14:32:11")
        sheet, log = FakeSheet(S, after_write=taken), FakeAlerts([R_FREE])
        with self.assertRaises(ActionError) as cm:
            take_turn(sheet.read, sheet.write, log.read, log.append, R_FREE, "김철수", NOW, "zzzz9999", sleep=lambda s: None)
        self.assertEqual((cm.exception.kind, log.appended), ("taken", []))
