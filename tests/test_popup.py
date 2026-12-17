import os
import unittest

# 테스트 중에는 실제 화면에 창을 띄우지 않도록 Qt를 불러오기 전에 설정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtWidgets import QApplication

from gsheet_desktop.ui.popup import PopupRequest, PopupWindow, format_remaining, popup_position


REQ = PopupRequest("r1", "예약한 서버가 비었습니다", "DEV-02 를 지금 사용하시겠습니까?", ("사용", "안 씀"), 300)

class FormatRemainingTest(unittest.TestCase):
    def test_minutes_and_seconds(self):
        self.assertEqual(format_remaining(272), "4:32")
    def test_rounds_up_partial_second(self):
        self.assertEqual(format_remaining(59.2), "1:00")
    def test_never_negative(self):
        self.assertEqual(format_remaining(-3), "0:00")

class PopupPositionTest(unittest.TestCase):
    AVAILABLE = QRect(0, 0, 1920, 1040)      # 작업 표시줄을 뺀 영역
    SIZE = QSize(320, 140)
    def test_windows_bottom_right(self):
        self.assertEqual(popup_position(self.AVAILABLE, self.SIZE, "win32"), QPoint(1584, 884))
    def test_macos_top_right(self):
        self.assertEqual(popup_position(QRect(0, 25, 1440, 875), self.SIZE, "darwin"), QPoint(1104, 41))

class PopupWindowTest(unittest.TestCase):   # setUpClass에서 QApplication 준비
    @classmethod
    def setUpClass(cls):
        # 프로세스마다 QApplication을 하나만 만들어 모든 테스트에서 공유한다.
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.popup = PopupWindow()
        self.answered, self.expired, self.counts = [], [], []
        self.popup.answered.connect(lambda i, c: self.answered.append((i, c)))
        self.popup.expired.connect(self.expired.append)
        self.popup.count_changed.connect(self.counts.append)

    def test_add_shows_window(self):
        self.popup.add_request(REQ, now=1000.0)
        self.assertTrue(self.popup.isVisible())
        self.assertEqual(self.popup.request_ids(), ["r1"])
        self.assertEqual(self.counts, [1])

    def test_duplicate_id_ignored(self):
        self.popup.add_request(REQ, now=1000.0)
        self.popup.add_request(REQ, now=1001.0)
        self.assertEqual(self.popup.request_ids(), ["r1"])

    def test_choose_emits_and_hides_when_empty(self):
        self.popup.add_request(REQ, now=1000.0)
        self.popup.choose("r1", "사용")
        self.assertEqual(self.answered, [("r1", "사용")])
        self.assertEqual(self.popup.request_ids(), [])
        self.assertFalse(self.popup.isVisible())
        self.assertEqual(self.counts, [1, 0])

    def test_tick_before_deadline_keeps_request(self):
        self.popup.add_request(REQ, now=1000.0)
        self.popup.tick(now=1299.0)
        self.assertEqual(self.expired, [])
        self.assertEqual(self.popup.request_ids(), ["r1"])

    def test_tick_at_deadline_expires(self):
        self.popup.add_request(REQ, now=1000.0)
        self.popup.tick(now=1300.0)
        self.assertEqual(self.expired, ["r1"])
        self.assertEqual(self.answered, [])
        self.assertFalse(self.popup.isVisible())

    def test_remove_is_silent(self):
        self.popup.add_request(REQ, now=1000.0)
        self.popup.remove_request("r1")
        self.popup.remove_request("없는-id")
        self.assertEqual((self.answered, self.expired), ([], []))
        self.assertEqual(self.popup.request_ids(), [])

    def test_two_requests_stack_and_expire_independently(self):
        other = PopupRequest("r2", "김철수 님의 확인 요청", "DEV-03 을 아직 사용 중이신가요?", ("계속 사용 중", "사용 종료"), 60)
        self.popup.add_request(REQ, now=1000.0)
        self.popup.add_request(other, now=1000.0)
        self.popup.tick(now=1060.0)
        self.assertEqual(self.expired, ["r2"])
        self.assertEqual(self.popup.request_ids(), ["r1"])
        self.assertTrue(self.popup.isVisible())


if __name__ == "__main__":
    unittest.main()
