import dataclasses
import re
import unittest
from datetime import datetime

from gsheet_desktop.alerts import (
    closing_of, my_reservation, open_reservations, queue_position,
    Alert, age_seconds, alert_row, incoming_checks, new_id, parse_alerts, reply_to, waiting_servers,
)


NOW = datetime(2026, 12, 17, 14, 32, 10)
REQ = Alert("2026-12-17 14:30:00", "확인요청", "DEV-02", "김철수", "홍길동", "-", "aaaa1111", "-")
OLD = Alert("2026-12-17 14:20:00", "확인요청", "DEV-05", "김철수", "홍길동", "-", "bbbb2222", "-")
REP = Alert("2026-12-17 14:31:00", "확인응답", "DEV-02", "홍길동", "김철수", "계속 사용 중", "cccc3333", "aaaa1111")

class AlertsTest(unittest.TestCase):
    def test_parse(self):
        rows = [[" 2026-12-17 14:30:00 ", "확인요청", "DEV-02", "김철수", "홍길동", "-", "aaaa1111", "-", "아홉째 칸"],
                ["2026-12-17 14:31:00", "예약", "DEV-02", "박영희"],                  # ID 없음
                [], ["", "", "", "", "", "", "dddd4444"],                              # 종류 없음
                ["깨진 시각", "확인요청", "DEV-03", "김철수", "홍길동", "-", "eeee5555"],
                ["2026-12-17 14:40:00", "확인요청", "DEV-09", "x", "y", "-", "aaaa1111", "-"]]   # 같은 ID
        self.assertEqual(parse_alerts(rows), (REQ, Alert("깨진 시각", "확인요청", "DEV-03", "김철수", "홍길동", "-", "eeee5555", "")))
        self.assertEqual(parse_alerts([]), ())
    def test_new_id(self):
        ids = {new_id() for _ in range(50)}
        self.assertEqual(len(ids), 50)
        self.assertTrue(all(re.fullmatch(r"[a-z0-9]{8}", i) for i in ids))
    def test_alert_row(self):
        self.assertEqual(alert_row(NOW, "확인요청", "DEV-02", "김철수", "aaaa1111", receiver="홍길동"),
                         ["2026-12-17 14:32:10", "확인요청", "DEV-02", "김철수", "홍길동", "-", "aaaa1111", "-"])
    def test_age_seconds(self):
        self.assertEqual(age_seconds(REQ, NOW), 130)
        self.assertEqual(age_seconds(dataclasses.replace(REQ, time="2026-12-17 14:32:40"), NOW), 0)
        self.assertIsNone(age_seconds(dataclasses.replace(REQ, time="2026-12-17 14:34:00"), NOW))
        self.assertIsNone(age_seconds(dataclasses.replace(REQ, time="깨진 시각"), NOW))
    def test_reply_to(self):
        second = dataclasses.replace(REP, id="ffff6666", content="사용 종료")
        self.assertEqual(reply_to((REQ, REP, second), "aaaa1111"), REP)
        self.assertIsNone(reply_to((REQ, OLD), "aaaa1111"))
        self.assertIsNone(reply_to((dataclasses.replace(REP, kind="확인요청"),), "aaaa1111"))
    def test_incoming_checks(self):
        mine = frozenset({"DEV-02", "DEV-05"})
        self.assertEqual(incoming_checks((REQ, OLD), "홍길동", mine, NOW), (REQ,))        # OLD는 5분 지남
        self.assertEqual(incoming_checks((REQ, REP), "홍길동", mine, NOW), ())            # 이미 응답함
        self.assertEqual(incoming_checks((REQ,), "홍길동", frozenset(), NOW), ())         # 이미 안 씀
        self.assertEqual(incoming_checks((REQ,), "김철수", mine, NOW), ())                # 내게 온 것이 아님
        self.assertEqual(incoming_checks((dataclasses.replace(REQ, time="깨짐"),), "홍길동", mine, NOW), ())
    def test_waiting_servers(self):
        self.assertEqual(waiting_servers((REQ, OLD), "김철수", NOW), frozenset({"DEV-02"}))
        self.assertEqual(waiting_servers((REQ, REP), "김철수", NOW), frozenset())
        self.assertEqual(waiting_servers((REQ,), "홍길동", NOW), frozenset())


def res(rid, sender, server="DEV-02", t="2026-12-17 14:00:00"):
    return Alert(t, "예약", server, sender, "-", "-", rid, "-")
def close(kind, ref, cid, sender="x", content="-"):
    return Alert("2026-12-17 14:10:00", kind, "DEV-02", sender, "-", content, cid, ref)

class ReservationTest(unittest.TestCase):
    def test_open_reservations_in_order(self):
        a, b, c, other = res("r1", "박영희"), res("r2", "김철수"), res("r3", "이민수"), res("r4", "김철수", server="DEV-09")
        self.assertEqual(open_reservations((a, b, c, other), "DEV-02"), (a, b, c))
        self.assertEqual(open_reservations((a, b, c, other), "DEV-01"), ())
    def test_each_closing_kind_closes(self):
        a, b, c, d = res("r1", "가"), res("r2", "나"), res("r3", "다"), res("r4", "라")
        alerts = (a, b, c, d, close("예약취소", "r1", "c1"), close("차례응답", "r2", "c2", content="안 씀"),
                  close("시간초과", "r3", "c3"), close("확인응답", "r4", "c4"))
        self.assertEqual(open_reservations(alerts, "DEV-02"), (d,))                 # 확인응답은 예약을 닫지 않는다
        self.assertEqual(closing_of(alerts, "r3").kind, "시간초과")
        self.assertIsNone(closing_of(alerts, "r4"))
    def test_same_person_counts_once(self):
        a, dup, b = res("r1", "김철수"), res("r2", "김철수"), res("r3", "박영희")
        self.assertEqual(open_reservations((a, dup, b), "DEV-02"), (a, b))
        closed_first = (a, dup, b, close("예약취소", "r1", "c1"))
        self.assertEqual(open_reservations(closed_first, "DEV-02"), (dup, b))       # 앞의 것이 닫히면 다음 것이 선다
    def test_position_and_mine(self):
        a, b = res("r1", "박영희"), res("r2", "김철수")
        self.assertEqual((queue_position((a, b), "DEV-02", "김철수"), queue_position((a, b), "DEV-02", "박영희")), (2, 1))
        self.assertIsNone(queue_position((a, b), "DEV-02", "이민수"))
        self.assertEqual(my_reservation((a, b), "DEV-02", "김철수"), b)
        self.assertIsNone(my_reservation((a, b), "DEV-09", "김철수"))
