import os
import unittest

# 테스트 중에는 실제 화면에 창을 띄우지 않도록 Qt를 불러오기 전에 설정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gsheet_desktop import APP_TITLE
from gsheet_desktop.ui.tray import TrayIcon, draw_icon, make_icon


class MakeIconTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 프로세스마다 QApplication을 하나만 만들어 모든 테스트에서 공유한다.
        cls.app = QApplication.instance() or QApplication([])

    def test_icon_sizes(self):
        for pending in (False, True):
            sizes = make_icon(pending).availableSizes()
            self.assertEqual(sorted(s.width() for s in sizes), [16, 20, 24, 32, 48, 64, 256])
            self.assertTrue(all(s.width() == s.height() for s in sizes))

    def test_pending_icon_differs(self):
        normal, pending = make_icon(False), make_icon(True)
        for size in normal.availableSizes():
            with self.subTest(size=size.width()):
                image = normal.pixmap(size, 1.0).toImage()
                marked = pending.pixmap(size, 1.0).toImage()
                self.assertEqual(image, draw_icon(size.width()).toImage())
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
                self.assertNotEqual(image, marked)
                self.assertEqual(marked.pixelColor(round(size.width() * 52 / 64),
                                                   round(size.height() * 12 / 64)).name(), "#eb303f")

class TrayIconTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 프로세스마다 QApplication을 하나만 만들어 모든 테스트에서 공유한다.
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tray = TrayIcon()
        self.opened, self.quits = [], []
        self.tray.open_requested.connect(lambda: self.opened.append(1))
        self.tray.quit_requested.connect(lambda: self.quits.append(1))

    def test_menu_has_open_and_quit(self):
        self.assertEqual([a.text() for a in self.tray.contextMenu().actions()], ["열기", "종료"])

    def test_menu_actions_emit(self):
        self.tray.open_action.trigger()
        self.tray.quit_action.trigger()
        self.assertEqual((len(self.opened), len(self.quits)), (1, 1))

    def test_pending_changes_tooltip(self):
        self.assertFalse(self.tray.is_pending())
        self.assertEqual(self.tray.toolTip(), APP_TITLE)
        self.tray.set_pending(True)
        self.assertTrue(self.tray.is_pending())
        self.assertEqual(self.tray.toolTip(), f"{APP_TITLE} — 응답 대기 중")

    def test_message_click_opens(self):
        self.tray.messageClicked.emit()
        self.assertEqual(len(self.opened), 1)


if __name__ == "__main__":
    unittest.main()
