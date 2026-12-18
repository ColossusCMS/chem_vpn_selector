import unittest

from PySide6.QtWidgets import QApplication, QDialog

from gsheet_desktop.settings import Settings
from gsheet_desktop.ui.settings_dialog import SettingsDialog


class SettingsDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, settings=Settings(45, 4), on=True, available=True):
        dialog = SettingsDialog(settings, on, available, "로그인: 김철수 (kim@example.kr)")
        # 자식 라벨을 검사하기 전에 부모 창이 사라지지 않도록 테스트가 끝날 때 닫는다.
        self.addCleanup(dialog.close)
        return dialog

    def test_shows_version(self):
        self.assertEqual(self.make().version_label.text(), "버전 1.0.0")

    def test_shows_current_values(self):
        d = self.make()
        self.assertEqual(d.windowTitle(), "설정")
        self.assertEqual(d.account_label.text(), "로그인: 김철수 (kim@example.kr)")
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
        self.assertEqual((d.poll_spin.minimum(), d.poll_spin.maximum()), (15, 600))
        self.assertEqual((d.usage_spin.minimum(), d.usage_spin.maximum()), (1, 24))
        results = []; d.finished.connect(results.append)
        d.save_button.click(); self.assertEqual(results, [QDialog.DialogCode.Accepted])
