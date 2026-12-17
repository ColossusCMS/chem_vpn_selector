import os
import unittest
import uuid

# 테스트 중에는 실제 화면에 창을 띄우지 않도록 Qt를 불러오기 전에 설정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gsheet_desktop.single_instance import SingleInstance


class SingleInstanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 프로세스마다 QApplication을 하나만 만들어 모든 테스트에서 공유한다.
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # 다른 테스트 실행이나 실제로 켜져 있는 프로그램과 겹치지 않게 매번 새 이름을 쓴다.
        self.key = f"gsheet-desktop-test-{uuid.uuid4().hex}"

    def test_first_is_primary(self):
        self.assertTrue(SingleInstance(self.key).is_primary())

    def test_second_is_not_primary_and_wakes_first(self):
        first = SingleInstance(self.key)
        woken = []
        first.activated.connect(lambda: woken.append(1))
        second = SingleInstance(self.key)
        self.assertFalse(second.is_primary())
        QTest.qWait(200)      # 신호가 전달되도록 이벤트 루프를 잠깐 돌린다
        self.assertEqual(len(woken), 1)

    def test_primary_again_after_first_is_gone(self):
        first = SingleInstance(self.key)
        first.deleteLater()
        del first
        QTest.qWait(100)
        self.assertTrue(SingleInstance(self.key).is_primary())


if __name__ == "__main__":
    unittest.main()
