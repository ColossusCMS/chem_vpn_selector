import dataclasses
import re
import unittest
from datetime import datetime

from gsheet_desktop.alerts import (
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
