import os
import unittest
from datetime import datetime

# 테스트 중에는 실제 화면에 창을 띄우지 않도록 Qt를 불러오기 전에 설정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gsheet_desktop import APP_TITLE
from gsheet_desktop.notify import Notifier
from gsheet_desktop.ui.popup import PopupRequest, PopupWindow


class FakeTray:
    def __init__(self):
        self.messages, self.pending = [], []
    def notify(self, title, text):
        self.messages.append((title, text))
    def set_pending(self, pending):
        self.pending.append(pending)

REQ = PopupRequest("r1", "김철수 님의 확인 요청", "DEV-03 을 아직 사용 중이신가요?", ("계속 사용 중", "사용 종료"), 300)

class NotifierTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 프로세스마다 QApplication을 하나만 만들어 모든 테스트에서 공유한다.
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tray, self.popup = FakeTray(), PopupWindow()
        # 테스트 중에는 소리를 내지 않고 알림음을 요청한 횟수만 기록한다.
        self.alerts = []
        self.notifier = Notifier(
            self.tray,
            self.popup,
            clock=lambda: datetime(2026, 12, 17, 14, 30, 5),
            alert=lambda: self.alerts.append(1),
        )
        self.history, self.answered, self.expired = [], [], []
        self.notifier.history_added.connect(lambda t, s: self.history.append((t, s)))
        self.notifier.answered.connect(lambda i, c: self.answered.append((i, c)))
        self.notifier.expired.connect(self.expired.append)

    def test_info_notifies_and_records(self):
        self.notifier.info("DEV-03을 2시간째 사용 중입니다")
        self.assertEqual(self.tray.messages, [(APP_TITLE, "DEV-03을 2시간째 사용 중입니다")])
        self.assertEqual(self.history, [("14:30", "DEV-03을 2시간째 사용 중입니다")])
        self.assertEqual(self.alerts, [])

    def test_ask_shows_popup_without_os_notification(self):
        self.notifier.ask(REQ)
        self.assertEqual(self.tray.messages, [])
        self.assertEqual(self.popup.request_ids(), ["r1"])
        self.assertEqual(self.tray.pending, [True])
        self.assertEqual(self.history, [])
        self.assertEqual(self.alerts, [1])

    def test_ask_same_id_twice_alerts_once(self):
        self.notifier.ask(REQ)
        self.notifier.ask(REQ)
        self.assertEqual(self.alerts, [1])

    def test_answer_is_relayed_and_pending_cleared(self):
        self.notifier.ask(REQ)
        self.popup.choose("r1", "사용 종료")
        self.assertEqual(self.answered, [("r1", "사용 종료")])
        self.assertEqual(self.tray.pending, [True, False])

    def test_expiry_is_relayed(self):
        self.popup.add_request(REQ, now=1000.0)
        self.popup.tick(now=1300.0)
        self.assertEqual(self.expired, ["r1"])
        self.assertEqual(self.tray.pending, [True, False])

    def test_cancel_is_silent(self):
        self.notifier.ask(REQ)
        self.notifier.cancel("r1")
        self.assertEqual((self.answered, self.expired), ([], []))
        self.assertEqual(self.tray.pending, [True, False])


if __name__ == "__main__":
    unittest.main()
