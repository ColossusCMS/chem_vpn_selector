import dataclasses
import unittest
from datetime import datetime, timedelta

from gsheet_desktop.alerts import Alert
from gsheet_desktop.board import Server, Snapshot
from gsheet_desktop.check_watch import CheckEvents, CheckWatch
from gsheet_desktop.ui.popup import PopupRequest


ME, NOW = "김철수", datetime(2026, 12, 17, 14, 32, 10)
MINE = Server(4, "DEV-03", "사용 중", "김철수", "2026-12-17 13:05:00", "")
IN = Alert("2026-12-17 14:30:00", "확인요청", "DEV-03", "홍길동", "김철수", "-", "in000001", "-")
OUT = Alert("2026-12-17 14:31:00", "확인요청", "DEV-02", "김철수", "홍길동", "-", "out00001", "-")
def snap(*alerts, servers=(MINE,)): return Snapshot(tuple(servers), ME, NOW, tuple(alerts))
def later(seconds): return NOW + timedelta(seconds=seconds)
def reply(to, content="계속 사용 중", rid="rep00001", sender="홍길동", receiver="김철수", server="DEV-02"):
    return Alert("2026-12-17 14:33:00", "확인응답", server, sender, receiver, content, rid, to)

class CheckWatchTest(unittest.TestCase):
    def test_incoming_makes_popup_once(self):
        w = CheckWatch(); events = w.check(snap(IN), NOW)
        self.assertEqual(events, CheckEvents(ask=(PopupRequest("in000001", "홍길동 님의 확인 요청",
                         "DEV-03: 아직 사용 중이신가요?", ("계속 사용 중", "사용 종료"), 170),)))
        self.assertEqual(w.request("in000001"), IN)
        self.assertEqual(w.check(snap(IN), later(30)), CheckEvents())
    def test_popup_closes_when_answered_elsewhere(self):
        w = CheckWatch(); w.check(snap(IN), NOW)
        mine_reply = reply("in000001", sender="김철수", receiver="홍길동", server="DEV-03")
        self.assertEqual(w.check(snap(IN, mine_reply), later(30)), CheckEvents(cancel=("in000001",)))
        self.assertEqual(w.check(snap(IN, mine_reply), later(60)), CheckEvents())
    def test_popup_closes_when_server_released(self):
        w = CheckWatch(); w.check(snap(IN), NOW)
        self.assertEqual(w.check(snap(IN, servers=()), later(30)), CheckEvents(cancel=("in000001",)))
    def test_answered_is_not_asked_or_cancelled_again(self):
        w = CheckWatch(); w.check(snap(IN), NOW); w.answered("in000001")
        self.assertEqual(w.check(snap(IN), later(30)), CheckEvents())               # 내 응답 줄이 아직 안 보이는 조회
        self.assertEqual(w.check(snap(IN, servers=()), later(60)), CheckEvents())
    def test_outgoing_reply_notifies_once(self):
        w = CheckWatch(); self.assertEqual(w.check(snap(OUT), NOW), CheckEvents())
        first, second = reply("out00001"), reply("out00001", content="사용 종료", rid="rep00002")
        self.assertEqual(w.check(snap(OUT, first, second), later(60)), CheckEvents(info=('홍길동 님: DEV-02 "계속 사용 중"',)))
        self.assertEqual(w.check(snap(OUT, first, second), later(90)), CheckEvents())
    def test_outgoing_no_reply_then_late_reply_is_silent(self):
        w = CheckWatch(); w.check(snap(OUT), NOW)
        self.assertEqual(w.check(snap(OUT), later(200)), CheckEvents())              # 요청 뒤 270초
        self.assertEqual(w.check(snap(OUT), later(230)), CheckEvents(info=("홍길동 님: DEV-02 확인 요청에 응답이 없습니다",)))
        self.assertEqual(w.check(snap(OUT, reply("out00001")), later(260)), CheckEvents())
    def test_first_check_is_baseline_and_reset(self):
        old = dataclasses.replace(OUT, time="2026-12-17 14:00:00", id="out00002")
        w = CheckWatch()
        self.assertEqual(w.check(snap(OUT, reply("out00001"), old, IN), NOW).info, ())   # 이미 끝난 것은 조용히
        self.assertEqual(w.reset(), ("in000001",))
        self.assertIsNone(w.request("in000001"))
        self.assertEqual(len(w.check(snap(IN), later(10)).ask), 1)                     # 다시 로그인하면 다시 띄운다
