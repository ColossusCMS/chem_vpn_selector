import os
import threading
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPalette
from PySide6.QtWidgets import QApplication

from gsheet_desktop import APP_TITLE, RELEASES_URL, REPO_URL, __version__, app as desktop
from gsheet_desktop.config import Config
from gsheet_desktop.settings import Settings
from gsheet_desktop.ui import theme
from gsheet_desktop.ui.main_window import MainWindow
from gsheet_desktop.ui.settings_dialog import SettingsDialog
from gsheet_desktop.ui.update_dialog import UpdateDialog
from gsheet_desktop.version import VersionResult, VersionStatus


class UpdateDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.browser = self.enterContext(patch.object(QDesktopServices, "openUrl", return_value=True))
        self.addCleanup(theme.apply_theme, self.app, theme.current.id)
        theme.apply_theme(self.app, "daylight")

    def test_text_download_link_and_close(self):
        d = UpdateDialog("1.1.0")
        self.addCleanup(d.close)
        d.show()
        self.assertEqual(d.windowTitle(), "새 버전 안내")
        self.assertEqual(d.message.text(), "새 버전 1.1.0이 있습니다.")
        self.assertEqual(d.current_label.text(), f"현재 버전 {__version__}")
        self.assertEqual(d.download_button.text(), "다운로드 페이지 열기")
        self.assertEqual(d.close_button.text(), "닫기")
        self.assertEqual(d.minimumSize(), d.maximumSize())
        d.close_button.click()
        self.assertFalse(d.isVisible())
        self.browser.assert_not_called()
        d.show()
        d.download_button.click()
        self.assertEqual(RELEASES_URL, REPO_URL + "/releases")
        self.browser.assert_called_once_with(QUrl(RELEASES_URL))
        self.assertFalse(d.isVisible())

    def test_open_settings_link_and_theme_change(self):
        d = SettingsDialog(Settings(), True, True, "로그인 계정: hong@example.com")
        update = UpdateDialog("1.1.0")
        self.addCleanup(d.close)
        self.addCleanup(update.close)
        d.show()
        update.show()
        self.assertFalse(d.update_link.isVisible())
        self.assertTrue(d.repo_link.isVisible())
        d.poll_spin.setValue(60)
        d.show_version_result(VersionResult(VersionStatus.NEW, "1.1.0"))
        theme.apply_theme(self.app, "deep-ocean")
        self.app.processEvents()
        self.assertEqual(d.update_link.text(), "다운로드 페이지")
        self.assertTrue(d.update_link.isVisible())
        self.assertTrue(d.repo_link.isVisible())
        self.assertEqual(d.width(), 460)
        self.assertEqual(d.minimumSize(), d.maximumSize())
        self.assertFalse(d.update_link.geometry().intersects(d.apply_button.geometry()))
        self.assertEqual(update.palette().color(QPalette.Window), QColor(theme.current.canvas))
        self.assertEqual(d.update_link.palette().color(QPalette.ButtonText), QColor(theme.current.primary))
        d.update_link.click()
        self.browser.assert_called_once_with(QUrl(RELEASES_URL))
        self.assertTrue(d.isVisible())
        self.assertTrue(d.apply_button.isEnabled())
        self.assertEqual(d.poll_spin.value(), 60)


class UpdateNoticeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.close)
        self.tray = Mock()
        popup = desktop.PopupWindow()
        self.addCleanup(popup.close)
        notifier = desktop.Notifier(self.tray, popup)
        self.history = Mock()
        notifier.history_added.connect(self.history)
        # 실제 로그인과 통신을 시작하지 않고 화면에 전달되는 신호만 재현한다.
        self.enterContext(patch.object(desktop, "KeyringTokenStore"))
        self.enterContext(patch.object(desktop, "system_autostart", return_value=None))
        self.poller = self.enterContext(patch.object(desktop, "Poller")).return_value
        # 안내 시나리오의 기준 버전은 실제 배포 버전과 독립적으로 고정한다.
        self.enterContext(patch("gsheet_desktop.version_watch.__version__", "1.0.0"))
        self.versions = desktop.VersionWatch(lambda: None)
        self.enterContext(patch.object(desktop, "VersionWatch", return_value=self.versions))
        self.enterContext(patch.object(self.versions, "start", wraps=self.versions.start))
        self.enterContext(patch.object(self.versions, "stop", wraps=self.versions.stop))
        self.addCleanup(self.versions.shutdown)
        self.account = desktop._connect_account(self.app, self.window, notifier,
                                                Config("sid", "id", "key"), Mock(), Settings())
        self.account.email = Mock(return_value="hong@example.com")
        self.account.state = Mock(return_value="signed_in")
        self.account.access_token = Mock(return_value="token")
        self.account.state_changed.emit("signed_in")

    def found(self, version):
        self.versions._deliver(self.versions._cancel, VersionResult(VersionStatus.NEW, version), False)
        self.app.processEvents()

    def open_settings(self):
        self.window.show()
        self.window.settings_requested.emit()
        return next(w for w in self.window.findChildren(SettingsDialog) if w.isVisible())

    def finish_check(self):
        self.versions._manual_worker.join(timeout=2)
        self.app.processEvents()
        self.assertFalse(self.versions.checking)

    def test_automatic_current_is_remembered_and_failures_are_silent(self):
        watch = self.versions
        watch._read(watch._cancel, lambda: "bad", False)
        d = self.open_settings()
        self.assertEqual(d.result_label.text(), "")
        watch._read(watch._cancel, lambda: "1.0", False)
        self.assertEqual(d.result_label.text(), "최신 버전입니다.")
        d.close()
        d = self.open_settings()
        self.assertEqual(d.result_label.text(), "최신 버전입니다.")
        watch._read(watch._cancel, lambda: None, False)
        self.assertEqual(d.result_label.text(), "최신 버전입니다.")
        self.assertIsNone(self.window.findChild(UpdateDialog))
        d.close()

    @patch.object(desktop, "fetch_version", return_value="1.1.0")
    def test_manual_repeats_notice_and_raises_existing_dialog(self, fetch):
        self.window.show()
        self.found("1.1.0")
        update = self.window.findChild(UpdateDialog)
        update.close()
        d = self.open_settings()
        d.check_button.click()
        self.finish_check()
        self.assertEqual(d.result_label.text(), "새 버전 1.1.0이 있습니다.")
        self.assertTrue(update.isVisible())
        self.assertIs(update.parentWidget(), d)
        with patch.object(update, "raise_") as raised, patch.object(update, "activateWindow") as activate:
            d.check_button.click()
            self.finish_check()
            raised.assert_called_once()
            activate.assert_called_once()
        self.assertEqual(self.window.findChildren(UpdateDialog), [update])
        self.assertEqual(fetch.call_count, 2)
        update.close()
        d.close()
        self.found("1.2.0")
        self.assertTrue(update.isVisible())
        self.assertIs(update.parentWidget(), self.window)
        self.tray.notify.assert_not_called()

    @patch.object(desktop, "fetch_version")
    def test_closing_settings_before_manual_result_is_silent(self, fetch):
        release = threading.Event()
        fetch.side_effect = lambda *args: release.wait(2) and "1.2"
        d = self.open_settings()
        d.check_button.click()
        self.versions._read(self.versions._cancel, lambda: "1.0", False)
        self.assertFalse(d.check_button.isEnabled())
        self.assertEqual(d.result_label.text(), "확인 중…")
        d.close()
        d = self.open_settings()
        self.assertFalse(d.check_button.isEnabled())
        d.close()
        release.set()
        self.finish_check()
        self.assertIsNone(self.window.findChild(UpdateDialog))
        self.tray.notify.assert_not_called()
        fetch.assert_called_once()
        d = self.open_settings()
        self.assertEqual(d.result_label.text(), "새 버전 1.2이 있습니다.")
        self.assertTrue(d.check_button.isEnabled())
        d.close()

    def test_starts_after_sign_in_and_stops_on_logout(self):
        self.poller.start.assert_called_once()
        self.versions.start.assert_called_once()
        self.account.state_changed.emit("signed_out")
        self.versions.stop.assert_called_once()
        self.poller.stop.assert_called_once()

    def test_visible_window_has_one_modeless_dialog_and_no_os_message(self):
        self.window.show()
        self.found("1.1.0")
        dialog = self.window.findChild(UpdateDialog)
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.windowModality(), Qt.NonModal)
        self.found("1.2.0")
        self.assertEqual(self.window.findChildren(UpdateDialog), [dialog])
        self.assertEqual(dialog.message.text(), "새 버전 1.2.0이 있습니다.")
        self.tray.notify.assert_not_called()
        dialog.close()
        self.window.hide()
        self.window.show()
        self.app.processEvents()
        self.assertFalse(dialog.isVisible())

    def test_tray_notifies_once_and_defers_dialog_until_show(self):
        self.found("1.1.0")
        self.tray.notify.assert_called_once_with(APP_TITLE, "새 버전 1.1.0이 있습니다.")
        self.history.assert_not_called()
        self.assertFalse(self.window.isVisible())
        self.assertIsNone(self.window.findChild(UpdateDialog))
        self.window.show_and_raise()
        self.app.processEvents()
        self.assertTrue(self.window.findChild(UpdateDialog).isVisible())
        self.tray.notify.assert_called_once()

    def test_settings_updates_both_during_and_after_discovery(self):
        self.window.show()
        self.window.settings_requested.emit()
        d = self.window.findChild(SettingsDialog)
        self.assertFalse(d.update_link.isVisible())
        self.found("1.1.0")
        self.assertTrue(d.update_link.isVisible())
        d.close()
        self.window.settings_requested.emit()
        reopened = next(w for w in self.window.findChildren(SettingsDialog) if w.isVisible())
        self.assertEqual(reopened.result_label.text(), "새 버전 1.1.0이 있습니다.")
        reopened.close()
