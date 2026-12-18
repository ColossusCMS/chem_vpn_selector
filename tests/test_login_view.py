import os
import unittest
from pathlib import Path
from unittest.mock import patch

# 별도의 실제 창을 띄우지 않고 Qt의 신호 전달과 화면 상태를 검사한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QPushButton

from gsheet_desktop.ui.login_view import LoginView


def shown(view):       # 부모가 화면에 없어도 "숨기지 않았는가"로 판단한다
    return [b.text() for b in (view.login_button, view.cancel_button, view.retry_button) if not b.isHidden()]

class LoginViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self): self.view = LoginView()

    def test_missing_config_shows_folder_and_two_actions(self):
        view = self.view
        path = Path("/Tools/업무 도구/config.json")
        view.show_config_needed(path)
        self.assertEqual(view.guide_label.text(), "설정 파일(config.json)을 찾지 못했습니다.")
        self.assertEqual(view.config_hint.text(), "아래 폴더에 config.json을 넣은 뒤 '다시 확인'을 눌러 주세요.")
        self.assertEqual(view.config_path.toPlainText(), str(path.parent))
        buttons = view.findChildren(QPushButton)
        self.assertNotIn("설정 파일 가져오기", [b.text() for b in buttons])
        self.assertCountEqual([b.text() for b in buttons if b.isVisibleTo(view)], ["폴더 열기", "다시 확인"])
        self.assertEqual(view.recheck_button.property("variant"), "primary")
        with patch.object(QDesktopServices, "openUrl") as open_url:
            view.folder_button.click()
            open_url.assert_called_once_with(QUrl.fromLocalFile(str(path.parent)))
        view.set_state("signed_out")
        self.assertTrue(view.config_area.isHidden())
        self.assertFalse(view.login_button.isHidden())

    def test_long_path_wraps_and_selects_as_one_line(self):
        view = self.view
        path = Path("/Tools") / ("abcdefghij" * 18) / "config.json"
        view.resize(800, 432)
        view.show_config_needed(path)
        self.addCleanup(view.close)
        view.show()
        self.app.processEvents()
        field = view.config_path
        self.assertTrue(field.isReadOnly())
        self.assertGreater(field.document().firstBlock().layout().lineCount(), 1)
        self.assertEqual(field.horizontalScrollBar().maximum(), 0)
        self.assertEqual(field.verticalScrollBar().maximum(), 0)
        field.selectAll()
        self.assertEqual(field.textCursor().selectedText(), str(path.parent))

    def test_states(self):
        expected = {
            "signed_out": ("구글 계정으로 로그인해 주세요.", ["구글 계정으로 로그인"]),
            "signing_in": ("브라우저에서 로그인을 진행해 주세요.", ["취소"]),
            "restoring": ("로그인 정보를 확인하는 중입니다…", []),
            "offline": ("구글에 연결하지 못했습니다.", ["다시 시도"]),
        }
        for state, (guide, buttons) in expected.items():
            self.view.set_state(state)
            self.assertEqual((self.view.guide_label.text(), shown(self.view)), (guide, buttons), state)
    def test_starts_signed_out(self):
        self.assertEqual(shown(self.view), ["구글 계정으로 로그인"])
    def test_message_shown_and_cleared_when_busy(self):
        self.view.set_message("구글에 연결할 수 없습니다. 네트워크를 확인해 주세요.")
        self.assertFalse(self.view.message_label.isHidden())
        self.view.set_state("signing_in")
        self.assertTrue(self.view.message_label.isHidden())
    def test_buttons_emit(self):
        got = []
        self.view.login_requested.connect(lambda: got.append("login"))
        self.view.cancel_requested.connect(lambda: got.append("cancel"))
        self.view.retry_requested.connect(lambda: got.append("retry"))
        self.view.login_button.click(); self.view.cancel_button.click(); self.view.retry_button.click()
        self.assertEqual(got, ["login", "cancel", "retry"])

    def test_copy_button_needs_signing_in_and_url(self):
        self.view.set_state("signing_in")
        self.assertTrue(self.view.copy_button.isHidden())
        self.view.set_login_url("https://accounts.google.com/o/oauth2/v2/auth?x=1")
        self.assertFalse(self.view.copy_button.isHidden())
        self.assertEqual(self.view.copy_button.text(), "로그인 주소 복사")

    def test_copy_puts_url_on_clipboard(self):
        self.view.set_state("signing_in")
        self.view.set_login_url("https://accounts.google.com/o/oauth2/v2/auth?x=1")
        self.view.copy_button.click()
        self.assertEqual(QApplication.clipboard().text(), "https://accounts.google.com/o/oauth2/v2/auth?x=1")
        self.assertEqual(self.view.message_label.text(), "주소를 복사했습니다. 원하는 브라우저의 주소창에 붙여 넣어 주세요.")
        self.assertFalse(self.view.message_label.isHidden())

    def test_url_is_dropped_when_leaving_signing_in(self):
        self.view.set_state("signing_in")
        self.view.set_login_url("https://accounts.google.com/o/oauth2/v2/auth?x=1")
        self.view.set_state("signed_out")
        self.assertTrue(self.view.copy_button.isHidden())
        self.view.set_state("signing_in")
        self.assertTrue(self.view.copy_button.isHidden())
