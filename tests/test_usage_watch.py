import unittest
from datetime import datetime

from gsheet_desktop.board import Server, Snapshot
from gsheet_desktop.usage_watch import UsageWatch


def snap(*servers): return Snapshot(tuple(servers), "김철수", datetime(2026, 12, 17, 9, 0))
def mine(started="2026-12-17 09:00:00", name="DEV-03"): return Server(4, name, "사용 중", "김철수", started, "")
def at(h, m=0): return datetime(2026, 12, 17, h, m)

class UsageWatchTest(unittest.TestCase):
    def test_set_interval_takes_a_new_baseline(self):
        w = UsageWatch(); w.check(snap(mine()), at(9, 1)); w.set_interval(1)
        self.assertEqual(w.check(snap(mine()), at(9, 30)), [])
        self.assertEqual(w.check(snap(mine()), at(10, 0)), ["DEV-03: 사용한 지 1시간이 지났습니다"])
    def test_interval_zero_turns_time_notices_off(self):
        w = UsageWatch(interval_hours=0); w.check(snap(mine()), at(9, 1))
        self.assertEqual(w.check(snap(mine()), at(23, 0)), [])
        other = Server(4, "DEV-03", "사용 중", "홍길동", "2026-12-17 09:30:00", "")
        self.assertEqual(len(w.check(snap(other), at(23, 1))), 1)

    def test_first_sight_is_silent_even_if_long(self):
        w = UsageWatch(); self.assertEqual(w.check(snap(mine()), at(14, 30)), [])
        self.assertEqual(w.check(snap(mine()), at(14, 59)), [])
        self.assertEqual(w.check(snap(mine()), at(15, 0)), ["DEV-03: 사용한 지 6시간이 지났습니다"])
    def test_notifies_once_per_step(self):
        w = UsageWatch(); w.check(snap(mine()), at(9, 1))
        self.assertEqual(w.check(snap(mine()), at(10, 59)), [])
        self.assertEqual(w.check(snap(mine()), at(11, 0)), ["DEV-03: 사용한 지 2시간이 지났습니다"])
        self.assertEqual(w.check(snap(mine()), at(11, 30)), [])
        self.assertEqual(w.check(snap(mine()), at(13, 5)), ["DEV-03: 사용한 지 4시간이 지났습니다"])
    def test_restart_of_same_server_counts_from_new_start(self):
        w = UsageWatch(); w.check(snap(mine()), at(9, 1)); w.check(snap(mine()), at(11, 0))
        again = mine(started="2026-12-17 12:00:00")
        self.assertEqual(w.check(snap(again), at(12, 1)), [])
        self.assertEqual(w.check(snap(again), at(14, 0)), ["DEV-03: 사용한 지 2시간이 지났습니다"])
    def test_unreadable_start_is_silent(self):
        w = UsageWatch(); w.check(snap(mine(started="어제부터")), at(9, 1))
        self.assertEqual(w.check(snap(mine(started="어제부터")), at(23, 0)), [])
    def test_changed_by_someone_else(self):
        w = UsageWatch(); w.check(snap(mine()), at(9, 1))
        other = Server(4, "DEV-03", "사용 중", "홍길동", "2026-12-17 09:30:00", "")
        self.assertEqual(w.check(snap(other), at(9, 31)), ["DEV-03: 내 사용 표시가 바뀌었습니다 (지금: 사용 중, 홍길동)"])
        self.assertEqual(w.check(snap(other), at(9, 32)), [])
        w2 = UsageWatch(); w2.check(snap(mine()), at(9, 1))
        cleared = Server(4, "DEV-03", "사용 가능", "", "-", "")
        self.assertEqual(w2.check(snap(cleared), at(9, 2)), ["DEV-03: 내 사용 표시가 바뀌었습니다 (지금: 사용 가능, 빈칸)"])
        w3 = UsageWatch(); w3.check(snap(mine()), at(9, 1))
        self.assertEqual(w3.check(snap(), at(9, 2)), ["DEV-03: 내 사용 표시가 바뀌었습니다 (시트에서 줄이 없어졌습니다)"])
    def test_expected_release_is_silent_and_survives_stale_snapshot(self):
        w = UsageWatch(); w.check(snap(mine()), at(9, 1)); w.expect_release("DEV-03")
        self.assertEqual(w.check(snap(mine()), at(9, 2)), [])            # 쓰기 전에 읽힌 낡은 결과
        free = Server(4, "DEV-03", "사용 가능", "-", "-", "")
        self.assertEqual(w.check(snap(free), at(9, 3)), [])
        w.check(snap(mine(started="2026-12-17 09:10:00")), at(9, 10))     # 다시 사용 시작
        self.assertEqual(w.check(snap(free), at(9, 20)), ["DEV-03: 내 사용 표시가 바뀌었습니다 (지금: 사용 가능, -)"])
    def test_cancel_expected_and_reset(self):
        w = UsageWatch(); w.check(snap(mine()), at(9, 1)); w.expect_release("DEV-03"); w.cancel_expected("DEV-03")
        free = Server(4, "DEV-03", "사용 가능", "-", "-", "")
        self.assertEqual(len(w.check(snap(free), at(9, 2))), 1)
        w.check(snap(mine()), at(9, 3)); w.reset()
        self.assertEqual(w.check(snap(free), at(9, 4)), [])
