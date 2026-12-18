import unittest
from datetime import datetime

from gsheet_desktop.alerts import Alert
from gsheet_desktop.board import (
    Server, build_snapshot, elapsed_text, is_mine, my_servers, parse_board,
    parse_roster, resolve_name, started_clock, started_label,
    elapsed_seconds, find_rows, started_text,
)


# 끝의 빈칸이 잘린 줄과 서버가 없는 줄을 섞어 실제 응답의 모양을 재현한다.
ROWS = [["DEV-01", "사용 가능", "-", "-"],
        ["DEV-02", "사용 중", "홍길동", "2026-12-17 09:10:00", "DB 이관 ~19시"],
        ["", "사용 중", "유령"],
        [" DEV-03 ", " 사용 중 ", " 김철수 ", "2026-12-17 13:05:00"],
        ["STG-01"]]

class ParseBoardTest(unittest.TestCase):
    def test_parses_and_pads(self):
        self.assertEqual(parse_board(ROWS), (
            Server(2, "DEV-01", "사용 가능", "-", "-", ""),
            Server(3, "DEV-02", "사용 중", "홍길동", "2026-12-17 09:10:00", "DB 이관 ~19시"),
            Server(5, "DEV-03", "사용 중", "김철수", "2026-12-17 13:05:00", ""),
            Server(6, "STG-01", "", "", "", "")))
    def test_empty(self):
        self.assertEqual(parse_board([]), ())
    def test_extra_columns_ignored(self):
        self.assertEqual(parse_board([["A", "사용 가능", "-", "-", "", "여섯째 칸"]]), (Server(2, "A", "사용 가능", "-", "-", ""),))

class RosterTest(unittest.TestCase):
    ROSTER = [[" Hong@Example.kr ", " 홍길동 "], ["kim@example.kr", "김철수"], ["", "이름만"], ["only@example.kr"],
              ["hong@example.kr", "다른이름"]]
    def test_parse(self):
        self.assertEqual(parse_roster(self.ROSTER), {"hong@example.kr": "홍길동", "kim@example.kr": "김철수"})
    def test_resolve_from_roster_ignores_case(self):
        self.assertEqual(resolve_name("HONG@example.kr ", parse_roster(self.ROSTER)), "홍길동")
    def test_resolve_falls_back_to_local_part(self):
        self.assertEqual(resolve_name("park.y@example.kr", {}), "park.y")

class MineTest(unittest.TestCase):
    def test_snapshot_carries_alerts(self):
        row = ["2026-12-17 14:30:00", "확인요청", "DEV-02", "김철수", "홍길동", "-", "aaaa1111", "-"]
        snap = build_snapshot(ROWS, [], "kim@example.kr", datetime(2026, 12, 17, 14, 32), [row])
        self.assertEqual(snap.alerts, (Alert(*row),))
        self.assertEqual(build_snapshot(ROWS, [], "kim@example.kr", datetime(2026, 12, 17, 14, 32)).alerts, ())

    def test_is_mine(self):
        s = parse_board(ROWS)
        self.assertEqual([is_mine(x, "홍길동") for x in s], [False, True, False, False])
    def test_free_row_with_my_name_is_not_mine(self):
        self.assertFalse(is_mine(Server(2, "A", "사용 가능", "홍길동", "-", ""), "홍길동"))
    def test_my_servers(self):
        snap = build_snapshot(ROWS, [["kim@example.kr", "김철수"]], "kim@example.kr", datetime(2026, 12, 17, 14, 32))
        self.assertEqual((snap.my_name, [s.name for s in my_servers(snap)]), ("김철수", ["DEV-03"]))
        self.assertEqual(snap.fetched_at, datetime(2026, 12, 17, 14, 32))

class ElapsedTest(unittest.TestCase):
    NOW = datetime(2026, 12, 17, 14, 32, 10)
    def test_formats(self):
        cases = {"2026-12-17 14:05:00": "27분째", "2026-12-17 13:05:00": "1시간 27분째",
                 "2026-12-17 14:32:00": "0분째", "2026-12-16 11:00:00": "1일 3시간째",
                 "2026-12-17 13:32:10": "1시간 0분째"}
        for started, text in cases.items():
            self.assertEqual(elapsed_text(started, self.NOW), text, started)
    def test_unparsable_or_future(self):
        for started in ("-", "", "2026. 12. 17 오후 1:05:00", "2026-12-17 13:05", "2026-12-18 00:00:00"):
            self.assertIsNone(elapsed_text(started, self.NOW), started)
    def test_started_clock(self):
        self.assertEqual(started_clock("2026-12-17 13:05:00"), "13:05")
        self.assertIsNone(started_clock("-"))


class StartedLabelTest(unittest.TestCase):
    def test_today(self):
        self.assertEqual(started_label("2026-12-18 12:08:24", datetime(2026, 12, 18, 14, 32)),
                         "12:08부터 · 2시간 23분째")

    def test_yesterday(self):
        self.assertEqual(started_label("2026-12-17 12:08:00", datetime(2026, 12, 18, 15, 8)),
                         "12-17 12:08부터 · 1일 3시간째")

    def test_previous_year(self):
        self.assertEqual(started_label("2025-12-31 23:50:00", datetime(2026, 1, 13, 1, 50)),
                         "2025-12-31 23:50부터 · 12일 2시간째")

    def test_invalid_or_future(self):
        for value in ("어제부터", "-", "2027-01-01 12:00:00"):
            self.assertIsNone(started_label(value, datetime(2026, 12, 18)), value)


class Stage5HelpersTest(unittest.TestCase):
    def test_started_text(self):
        self.assertEqual(started_text(datetime(2026, 12, 7, 9, 5, 3)), "2026-12-07 09:05:03")
    def test_elapsed_seconds(self):
        now = datetime(2026, 12, 17, 14, 32, 10)
        self.assertEqual(elapsed_seconds("2026-12-17 12:32:10", now), 7200)
        self.assertIsNone(elapsed_seconds("-", now))
        self.assertIsNone(elapsed_seconds("2026-12-18 00:00:00", now))
    def test_find_rows(self):
        servers = (Server(2, "A", "사용 가능", "-", "-", ""), Server(3, "B", "", "", "", ""),
                   Server(4, "A", "사용 중", "홍길동", "-", ""))
        self.assertEqual([s.row for s in find_rows(servers, "A")], [2, 4])
        self.assertEqual(find_rows(servers, "C"), ())
