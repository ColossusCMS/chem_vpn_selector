import os
import platform
import unittest

# 테스트 중에는 실제 화면에 창이 뜨지 않도록 Qt를 불러오기 전에 설정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QApplication

from gsheet_desktop.ui.main_window import MainWindow


class MainWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Qt 창을 만들려면 QApplication이 필요하고, 한 프로세스에 하나만 둘 수 있다.
        cls.app = QApplication.instance() or QApplication([])

    def test_title(self):
        self.assertEqual(MainWindow().windowTitle(), "서버 현황")

    def test_initial_size(self):
        window = MainWindow()
        self.assertEqual((window.width(), window.height()), (900, 600))

    def test_status_shows_python_and_qt_versions(self):
        # 창이 사라지면 그 안의 라벨도 사라지므로 글자를 읽을 때까지 창을 보관한다.
        window = MainWindow()
        text = window.status_label.text()
        self.assertIn(platform.python_version(), text)
        self.assertIn(qVersion(), text)


if __name__ == "__main__":
    unittest.main()
