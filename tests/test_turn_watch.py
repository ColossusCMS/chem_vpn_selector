import unittest
from datetime import datetime, timedelta

from gsheet_desktop.alerts import Alert
from gsheet_desktop.board import Server, Snapshot
from gsheet_desktop.turn_watch import Closing, TurnEvents, TurnWatch
from gsheet_desktop.ui.popup import PopupRequest


ME, T0 = "김철수", datetime(2026, 12, 17, 14, 30, 0)
FREE = Server(2, "DEV-02", "사용 가능", "-", "-", "")
BUSY = Server(2, "DEV-02", "사용 중", "홍길동", "2026-12-17 09:10:00", "")
MINE = Server(2, "DEV-02", "사용 중", "김철수", "2026-12-17 14:29:00", "")
def res(rid, sender): return Alert("2026-12-17 14:00:00", "예약", "DEV-02", sender, "-", "-", rid, "-")
def closed(kind, ref, cid, sender="박영희"): return Alert("2026-12-17 14:20:00", kind, "DEV-02", sender, "-", "-", cid, ref)
R_ME, R_PARK, R_LEE = res("resme001", "김철수"), res("respark1", "박영희"), res("reslee01", "이민수")
def snap(server, *alerts): return Snapshot((server,), ME, T0, tuple(alerts))
def later(s): return T0 + timedelta(seconds=s)
POPUP = PopupRequest("resme001", "예약한 서버가 비었습니다", "DEV-02: 지금 사용하시겠습니까?", ("사용", "안 씀"), 300)
NOTHING = TurnEvents()

class TurnWatchTest(unittest.TestCase):
    def poll(self, w, s, start, end):                 # 30초마다 조회한 것처럼 부르고 결과를 모은다
        return [w.check(s, later(t)) for t in range(start, end + 1, 30)]

    def test_long_poll_interval_still_counts_as_continuous(self):
        w = TurnWatch(); w.set_poll_seconds(120); s = snap(FREE, R_PARK, R_ME)
        events = [w.check(s, later(t)) for t in range(0, 241, 120)]          # 0, 120, 240초
        self.assertEqual(events, [NOTHING] * 3)
        self.assertEqual(len(w.check(s, later(360)).close), 1)                # 360초 동안 이어서 봤다
        w2 = TurnWatch(); w2.set_poll_seconds(120); w2.check(s, T0)
        self.assertEqual(w2.check(s, later(400)), NOTHING)                    # 360초를 넘는 공백은 끊긴 것이다

    def test_first_and_free_asks_once(self):
        w = TurnWatch()
        self.assertEqual(w.check(snap(FREE, R_ME), T0), TurnEvents(ask=(POPUP,)))
        self.assertEqual(w.request("resme001"), R_ME)
        self.assertEqual(w.check(snap(FREE, R_ME), later(30)), NOTHING)

    def test_no_popup_when_busy_or_not_first(self):
        w = TurnWatch()
        self.assertEqual(w.check(snap(BUSY, R_ME), T0), NOTHING)
        self.assertEqual(w.check(snap(FREE, R_PARK, R_ME), later(30)), NOTHING)

    def test_someone_takes_it_while_popup_is_open(self):
        w = TurnWatch(); w.check(snap(FREE, R_ME), T0)
        self.assertEqual(w.check(snap(BUSY, R_ME), later(30)), TurnEvents(
            cancel=("resme001",), info=("DEV-02: 다른 사람이 먼저 사용을 시작했습니다. 예약은 유지됩니다.",)))
        self.assertEqual(w.check(snap(FREE, R_ME), later(60)), TurnEvents(ask=(POPUP,)))

    def test_using_it_directly_closes_reservation(self):
        done = Closing(R_ME, "차례응답", "사용", "-")
        w = TurnWatch(); w.check(snap(FREE, R_ME), T0)
        self.assertEqual(w.check(snap(MINE, R_ME), later(30)), TurnEvents(cancel=("resme001",), close=(done,)))
        self.assertEqual(w.check(snap(MINE, R_ME), later(60)), NOTHING)               # 60초 안에는 다시 내지 않는다
        self.assertEqual(w.check(snap(MINE, R_ME), later(90)), TurnEvents(close=(done,)))
        self.assertEqual(TurnWatch().check(snap(MINE, R_ME), T0), TurnEvents(close=(done,)))

    def test_popup_closes_when_reservation_is_closed_elsewhere(self):
        w = TurnWatch(); w.check(snap(FREE, R_ME), T0)
        mine_cancel = closed("예약취소", "resme001", "c0000001", sender="김철수")
        self.assertEqual(w.check(snap(FREE, R_ME, mine_cancel), later(30)), TurnEvents(cancel=("resme001",)))

    def test_waiter_times_out_the_first_after_330_seconds(self):
        w = TurnWatch(); s = snap(FREE, R_PARK, R_ME)
        self.assertEqual(self.poll(w, s, 0, 300), [NOTHING] * 11)
        out = Closing(R_PARK, "시간초과", "-", "박영희")
        self.assertEqual(w.check(s, later(330)), TurnEvents(close=(out,)))
        self.assertEqual(w.check(s, later(360)), NOTHING)
        self.assertEqual(w.check(s, later(390)), TurnEvents(close=(out,)))            # 아직 열려 보이면 60초 뒤 다시

    def test_observation_restarts_when_server_or_first_changes(self):
        w = TurnWatch(); self.poll(w, snap(FREE, R_PARK, R_ME), 0, 300)
        self.assertEqual(w.check(snap(BUSY, R_PARK, R_ME), later(310)), NOTHING)
        self.assertEqual(self.poll(w, snap(FREE, R_PARK, R_ME), 340, 640), [NOTHING] * 11)
        self.assertEqual(len(w.check(snap(FREE, R_PARK, R_ME), later(670)).close), 1)
        w2 = TurnWatch(); self.poll(w2, snap(FREE, R_PARK, R_ME), 0, 300)
        new_first = snap(FREE, R_PARK, closed("예약취소", "respark1", "c0000002"), R_LEE, R_ME)
        self.assertEqual(self.poll(w2, new_first, 330, 630), [NOTHING] * 11)           # 1번이 이민수로 바뀌었다
        self.assertEqual(w2.check(new_first, later(660)).close, (Closing(R_LEE, "시간초과", "-", "이민수"),))

    def test_gap_longer_than_90_seconds_restarts_observation(self):
        w = TurnWatch(); s = snap(FREE, R_PARK, R_ME)
        w.check(s, T0); w.check(s, later(30))
        self.assertEqual(w.check(s, later(400)), NOTHING)                             # 370초 동안 보지 못했다
        self.assertEqual(self.poll(w, s, 430, 700), [NOTHING] * 10)
        self.assertEqual(len(w.check(s, later(730)).close), 1)

    def test_missed_turn_notice_answered_and_reset(self):
        w = TurnWatch(); w.check(snap(BUSY, R_ME), T0)
        timed_out = snap(BUSY, R_ME, closed("시간초과", "resme001", "c0000003"))
        self.assertEqual(w.check(timed_out, later(30)), TurnEvents(info=("DEV-02: 예약 차례가 지나갔습니다",)))
        self.assertEqual(w.check(timed_out, later(60)), NOTHING)
        w2 = TurnWatch(); w2.check(snap(FREE, R_ME), T0); w2.answered("resme001")
        self.assertEqual(w2.check(snap(FREE, R_ME), later(30)), NOTHING)               # 답을 기록하는 중
        w3 = TurnWatch(); w3.check(snap(FREE, R_ME), T0)
        self.assertEqual(w3.reset(), ("resme001",))
        self.assertIsNone(w3.request("resme001"))
