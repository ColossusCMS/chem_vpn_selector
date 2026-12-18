import unittest
from unittest.mock import Mock, call, patch

from PySide6.QtCore import QPoint, QRect, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from gsheet_desktop import REPO_URL, __version__
from gsheet_desktop import app as desktop
from gsheet_desktop.settings import Settings
from gsheet_desktop.ui import theme
from gsheet_desktop.ui.settings_dialog import SettingsDialog
from gsheet_desktop.version import VersionResult, VersionStatus


class SettingsDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, settings=Settings(45, 4), on=True, available=True):
        dialog = SettingsDialog(settings, on, available, "로그인 계정: 김철수 (kim@example.kr)")
        # 자식 라벨을 검사하기 전에 부모 창이 사라지지 않도록 테스트가 끝날 때 닫는다.
        self.addCleanup(dialog.close)
        return dialog

    def test_shows_version(self):
        self.assertEqual(self.make().version_label.text(), f"버전 {__version__}")

    def test_version_row_and_result_keep_geometry(self):
        for available in (True, False):
            with self.subTest(available=available):
                d = self.make(available=available)
                d.show()
                self.app.processEvents()
                size = d.size()
                self.assertEqual(d.check_button.text(), "업데이트 확인")
                self.assertEqual(d.result_label.text(), "")
                auto = d.autostart_check if available else d.autostart_note
                self.assertGreater(d.version_label.y(), auto.geometry().bottom())
                self.assertLess(d.version_label.geometry().right(), d.check_button.x())
                self.assertGreaterEqual(d.version_label.width(), d.version_label.sizeHint().width())
                self.assertEqual(d.version_label.geometry().center().y(), d.check_button.geometry().center().y())
                for field in (d.theme_combo, d.poll_spin, d.usage_spin):
                    self.assertEqual(d.check_button.size(), field.size())
                    self.assertEqual(d.check_button.x(), field.x())
                self.assertEqual(d.repo_link.x(), d.version_label.x())
                self.assertLess(d.check_button.geometry().bottom(), d.result_label.y())
                self.assertLess(d.result_label.geometry().bottom(), d.repo_link.y())
                d.show_version_result(VersionResult(VersionStatus.NEW, "1.1.0"))
                self.app.processEvents()
                self.assertEqual(d.size(), size)
                self.assertEqual(d.minimumSize(), d.maximumSize())
                self.assertTrue(d.rect().contains(d.update_link.geometry()))
                self.assertLess(d.result_label.geometry().right(), d.update_link.x())

    def test_check_locks_button_once_and_shows_each_outcome(self):
        d = self.make()
        d.show()
        requested = Mock()
        d.check_requested.connect(requested)
        for result, message in (
            (VersionResult(VersionStatus.NEW, "1.1.0"), "새 버전 1.1.0이 있습니다."),
            (VersionResult(VersionStatus.CURRENT), "최신 버전입니다."),
            (VersionResult(VersionStatus.FAILED), "버전 정보를 확인하지 못했습니다."),
        ):
            requested.reset_mock()
            d.check_button.click()
            d.check_button.click()
            requested.assert_called_once_with()
            self.assertFalse(d.check_button.isEnabled())
            self.assertTrue(d._spin_timer.isActive())
            self.assertEqual(d.result_label.text(), "확인 중…")
            self.assertFalse(d.update_link.isVisible())
            d.show_version_result(result)
            self.assertFalse(d._spin_timer.isActive())
            self.assertTrue(d.check_button.isEnabled())
            self.assertEqual(d.result_label.text(), message)
            self.assertEqual(d.update_link.isVisible(), result.status == VersionStatus.NEW)
            self.assertFalse(d.apply_button.isEnabled())

    def test_fixed_size_with_and_without_autostart_note(self):
        for available in (True, False):
            with self.subTest(available=available):
                dialog = self.make(available=available)
                dialog.show()
                self.app.processEvents()
                self.assertEqual(dialog.width(), 460)
                self.assertEqual(dialog.minimumSize(), dialog.maximumSize())
                self.assertFalse(dialog.windowFlags() & Qt.WindowMaximizeButtonHint)
                dialog.resize(600, 200)
                self.assertEqual(dialog.size(), dialog.minimumSize())

    def test_all_visible_widgets_fit_in_both_dialogs(self):
        packaged = self.make(available=True)
        source = self.make(available=False)
        for dialog in (packaged, source):
            dialog.show()
            self.app.processEvents()
            for widget in dialog.findChildren(QWidget):
                if widget.isVisible():
                    bounds = QRect(widget.mapTo(dialog, QPoint()), widget.size())
                    self.assertTrue(dialog.rect().contains(bounds), (widget, bounds))
        self.assertTrue(source.autostart_note.isVisible())
        self.assertGreater(source.height(), packaged.height())

    @patch.object(QDesktopServices, "openUrl")
    def test_repo_link_opens_url_without_finishing_dialog(self, open_url):
        dialog = self.make()
        dialog.show()
        link = dialog.repo_link
        self.assertEqual(link.text(), "GitHub 저장소")
        self.assertEqual(link.toolTip(), REPO_URL)
        self.assertEqual(link.cursor().shape(), Qt.PointingHandCursor)
        results = []
        dialog.finished.connect(results.append)
        for success in (True, False):
            with self.subTest(success=success):
                open_url.reset_mock()
                open_url.return_value = success
                QTest.mouseClick(link, Qt.LeftButton)
                open_url.assert_called_once_with(QUrl(REPO_URL))
                self.assertTrue(dialog.isVisible())
                self.assertEqual(results, [])

    @patch.object(QDesktopServices, "openUrl", return_value=True)
    def test_repo_link_keyboard_does_not_trigger_apply(self, open_url):
        dialog = self.make()
        requested = Mock()
        dialog.apply_requested.connect(requested)
        dialog.poll_spin.setValue(90)
        dialog.show()
        dialog.activateWindow()
        self.app.processEvents()
        dialog.autostart_check.setFocus()
        QTest.keyClick(dialog.autostart_check, Qt.Key_Tab)
        self.assertIs(dialog.focusWidget(), dialog.check_button)
        QTest.keyClick(dialog.check_button, Qt.Key_Tab)
        self.assertIs(dialog.focusWidget(), dialog.repo_link)
        for key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            with self.subTest(key=key):
                open_url.reset_mock()
                QTest.keyClick(dialog.repo_link, key)
                open_url.assert_called_once_with(QUrl(REPO_URL))
                self.assertTrue(dialog.isVisible())
                self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
                requested.assert_not_called()

    def test_repo_link_tracks_theme_while_open(self):
        self.addCleanup(theme.apply_theme, self.app, theme.current.id)
        dialog = self.make()
        dialog.show()
        for choice in theme.THEMES:
            with self.subTest(theme=choice.id):
                theme.apply_theme(self.app, choice.id)
                self.app.processEvents()
                color = dialog.repo_link.palette().color(QPalette.ButtonText)
                self.assertEqual(color, QColor(choice.primary))

    def test_theme_choices_and_current_selection(self):
        combo = self.make(Settings(theme="warm-paper")).theme_combo
        self.assertEqual([combo.itemText(i) for i in range(combo.count())], [
            "Daylight", "Deep Ocean", "Dark Gold", "Evergreen", "Lavender Mist",
            "Warm Paper", "Monochrome",
        ])
        self.assertEqual(combo.currentText(), "Warm Paper")

    def test_apply_emits_theme_id_and_keeps_dialog_open(self):
        dialog = self.make()
        dialog.show()
        requested = Mock()
        dialog.apply_requested.connect(requested)
        dialog.theme_combo.setCurrentText("Lavender Mist")
        dialog.apply_button.click()
        requested.assert_called_once_with(Settings(45, 4, "lavender-mist"), True)
        self.assertTrue(dialog.isVisible())
        self.assertFalse(dialog.apply_button.isEnabled())

    def test_close_discards_only_unapplied_changes(self):
        original = theme.current
        for action in ("닫기", "Esc", "창 닫기"):
            with self.subTest(action=action):
                dialog = self.make()
                dialog.show()
                requested = Mock()
                dialog.apply_requested.connect(requested)
                dialog.poll_spin.setValue(60)
                dialog.apply_button.click()
                dialog.theme_combo.setCurrentText("Deep Ocean")
                self.assertIs(theme.current, original)
                if action == "닫기":
                    dialog.close_button.click()
                elif action == "Esc":
                    QTest.keyClick(dialog, Qt.Key_Escape)
                else:
                    dialog.close()
                self.assertFalse(dialog.isVisible())
                self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
                requested.assert_called_once_with(Settings(60, 4), True)
                self.assertIs(theme.current, original)

    def test_apply_enabled_only_while_effective_values_differ(self):
        d = self.make()
        self.assertFalse(d.apply_button.isEnabled())
        for setter, changed, original in (
            (d.theme_combo.setCurrentIndex, 1, 0),
            (d.poll_spin.setValue, 60, 45),
            (d.usage_spin.setValue, 6, 4),
            (d.usage_check.setChecked, False, True),
            (d.autostart_check.setChecked, False, True),
        ):
            with self.subTest(control=setter):
                setter(changed)
                self.assertTrue(d.apply_button.isEnabled())
                setter(original)
                self.assertFalse(d.apply_button.isEnabled())
        d.usage_check.setChecked(False)
        d.apply_button.click()
        d.usage_check.setChecked(True)
        d.usage_spin.setValue(8)
        d.usage_check.setChecked(False)
        self.assertFalse(d.apply_button.isEnabled())

    def test_enter_applies_each_change_once(self):
        dialog = self.make()
        dialog.show()
        requested = Mock()
        dialog.apply_requested.connect(requested)
        QTest.keyClick(dialog, Qt.Key_Return)
        requested.assert_not_called()
        for seconds in (60, 45):
            dialog.poll_spin.setValue(seconds)
            self.assertTrue(dialog.apply_button.isEnabled())
            QTest.keyClick(dialog.poll_spin, Qt.Key_Return)
            self.assertTrue(dialog.isVisible())
            self.assertFalse(dialog.apply_button.isEnabled())
            QTest.keyClick(dialog, Qt.Key_Enter)
        self.assertEqual(requested.call_args_list, [
            call(Settings(60, 4), True), call(Settings(45, 4), True),
        ])

    @patch.object(desktop, "system_autostart")
    @patch.object(desktop, "KeyringTokenStore")
    def test_app_applies_theme_and_recovers_from_autostart_failure(self, token_store, system_auto):
        self.addCleanup(theme.apply_theme, self.app, theme.current.id)
        theme.apply_theme(self.app, "daylight")
        window = desktop.MainWindow()
        self.addCleanup(window.close)
        store, notifier = Mock(), Mock()
        auto = system_auto.return_value
        auto.is_enabled.return_value = False
        # 복원과 시트 조회를 시작하지 않고 설정 창을 여는 로그인 상태만 흉내 낸다.
        account = desktop._connect_account(self.app, window, notifier, None, store, Settings())
        account.state = Mock(return_value="signed_in")
        account.email = Mock(return_value="kim@example.kr")
        window.settings_requested.emit()
        dialog = window.findChild(SettingsDialog)
        self.addCleanup(dialog.close)
        dialog.autostart_check.setChecked(True)
        dialog.theme_combo.setCurrentText("Deep Ocean")
        dialog.apply_button.click()
        self.app.processEvents()
        ocean = QColor(theme.get_theme("deep-ocean").canvas)
        self.assertEqual(dialog.palette().color(QPalette.Window), ocean)
        self.assertEqual(window.palette().color(QPalette.Window), ocean)
        self.assertTrue(dialog.isVisible())
        self.assertFalse(dialog.apply_button.isEnabled())
        auto.set_enabled.side_effect = OSError()
        dialog.autostart_check.setChecked(False)
        dialog.poll_spin.setValue(30)
        dialog.apply_button.click()
        self.assertTrue(dialog.autostart_check.isChecked())
        self.assertFalse(dialog.apply_button.isEnabled())
        notifier.info.assert_called_with("자동 실행을 설정하지 못했습니다.")
        self.assertEqual(auto.set_enabled.call_args_list, [call(True), call(False)])
        dialog.poll_spin.setValue(90)
        dialog.close_button.click()
        self.assertEqual(store.save.call_args_list, [
            call(Settings(15, 2, "deep-ocean")), call(Settings(30, 2, "deep-ocean")),
        ])
        token_store.return_value.load.assert_not_called()

    def test_shows_current_values(self):
        d = self.make()
        self.assertEqual(d.windowTitle(), "설정")
        self.assertEqual(d.account_label.text(), "로그인 계정: 김철수 (kim@example.kr)")
        self.assertEqual((d.poll_spin.value(), d.usage_check.isChecked(), d.usage_spin.value()), (45, True, 4))
        self.assertTrue(d.autostart_check.isChecked() and d.autostart_check.isEnabled())
        self.assertTrue(d.autostart_note.isHidden())
        self.assertEqual(d.values(), (Settings(45, 4), True))
    def test_values_after_edit(self):
        d = self.make(); d.poll_spin.setValue(120); d.usage_spin.setValue(1); d.autostart_check.setChecked(False)
        self.assertEqual(d.values(), (Settings(120, 1), False))
    def test_usage_off(self):
        d = self.make(settings=Settings(30, 0))
        self.assertEqual((d.usage_check.isChecked(), d.usage_spin.value(), d.usage_spin.isEnabled()), (False, 2, False))
        self.assertEqual(d.values()[0], Settings(30, 0))
        d.usage_check.setChecked(True)
        self.assertTrue(d.usage_spin.isEnabled()); self.assertEqual(d.values()[0], Settings(30, 2))
        d.usage_check.setChecked(False); self.assertEqual(d.values()[0].usage_hours, 0)
    def test_autostart_unavailable(self):
        d = self.make(on=False, available=False)
        self.assertFalse(d.autostart_check.isEnabled()); self.assertFalse(d.autostart_check.isChecked())
        self.assertFalse(d.autostart_note.isHidden())
        self.assertEqual(d.autostart_note.text(), "실행 파일(exe·app)로 실행할 때만 설정할 수 있습니다")
        self.assertEqual(d.values()[1], False)
    def test_ranges_and_buttons(self):
        d = self.make()
        self.assertEqual((d.poll_spin.minimum(), d.poll_spin.maximum()), (10, 600))
        self.assertEqual((d.usage_spin.minimum(), d.usage_spin.maximum()), (1, 24))
        self.assertEqual(d.apply_button.text(), "적용")
        self.assertEqual(d.close_button.text(), "닫기")
        self.assertFalse(d.apply_button.isEnabled())
