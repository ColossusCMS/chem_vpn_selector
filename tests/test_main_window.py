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

    def test_close_hides_to_tray(self):
        window = MainWindow(close_to_tray=True)
        hidden = []
        window.hidden_to_tray.connect(lambda: hidden.append(1))
        window.show()
        window.close()
        self.assertFalse(window.isVisible())
        self.assertEqual(len(hidden), 1)

    def test_close_without_tray_does_not_signal(self):
        window = MainWindow()
        hidden = []
        window.hidden_to_tray.connect(lambda: hidden.append(1))
        window.show()
        window.close()
        self.assertEqual(hidden, [])

    def test_history_newest_first(self):
        window = MainWindow()
        window.add_history("14:12", "첫 번째")
        window.add_history("14:30", "두 번째")
        self.assertEqual(window.history_list.item(0).text(), "14:30  두 번째")
        self.assertEqual(window.history_list.item(1).text(), "14:12  첫 번째")

    def test_history_keeps_latest_100(self):
        window = MainWindow()
        for i in range(101):
            window.add_history("00:00", f"알림 {i}")
        self.assertEqual(window.history_list.count(), 100)
        self.assertEqual(window.history_list.item(0).text(), "00:00  알림 100")
        self.assertEqual(window.history_list.item(99).text(), "00:00  알림 1")

    def test_demo_buttons_emit(self):
        window = MainWindow()
        got = []
        window.info_demo_requested.connect(lambda: got.append("info"))
        window.ask_demo_requested.connect(lambda: got.append("ask"))
        window.info_button.click()
        window.ask_button.click()
        self.assertEqual(got, ["info", "ask"])

    def test_show_and_raise_restores_minimized(self):
        window = MainWindow()
        window.showMinimized()
        window.show_and_raise()
        self.assertTrue(window.isVisible())
        self.assertFalse(window.isMinimized())


    def test_starts_on_login_view(self):
        window = MainWindow()
        self.assertIs(window.centralWidget().currentWidget(), window.login_view)

    def test_signed_in_shows_content_with_email(self):
        window = MainWindow()
        window.show_account_state("signed_in", "hong@example.kr")
        self.assertIsNot(window.centralWidget().currentWidget(), window.login_view)
        self.assertEqual(window.account_label.text(), "로그인됨: hong@example.kr")

    def test_back_to_login_view_on_sign_out(self):
        window = MainWindow()
        window.show_account_state("signed_in", "hong@example.kr")
        window.show_account_state("signed_out", None)
        self.assertIs(window.centralWidget().currentWidget(), window.login_view)

    def test_login_signals_are_relayed(self):
        window = MainWindow(); got = []
        window.login_requested.connect(lambda: got.append("login"))
        window.login_cancel_requested.connect(lambda: got.append("cancel"))
        window.login_retry_requested.connect(lambda: got.append("retry"))
        window.logout_requested.connect(lambda: got.append("logout"))
        window.login_view.login_button.click(); window.login_view.cancel_button.click()
        window.login_view.retry_button.click(); window.logout_button.click()
        self.assertEqual(got, ["login", "cancel", "retry", "logout"])

    def test_login_message_goes_to_login_view(self):
        window = MainWindow()
        window.show_login_message("config.json에 client_id 값이 없습니다")
        self.assertEqual(window.login_view.message_label.text(), "config.json에 client_id 값이 없습니다")

    def test_login_url_goes_to_login_view(self):
        window = MainWindow()
        window.login_view.set_state("signing_in")
        window.show_login_url("https://accounts.google.com/o/oauth2/v2/auth?x=1")
        self.assertFalse(window.login_view.copy_button.isHidden())


if __name__ == "__main__":
    unittest.main()
