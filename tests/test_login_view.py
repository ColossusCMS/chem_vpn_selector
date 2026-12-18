import os
import unittest

# 별도의 실제 창을 띄우지 않고 Qt의 신호 전달과 화면 상태를 검사한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gsheet_desktop.ui.login_view import LoginView


def shown(view):       # 부모가 화면에 없어도 "숨기지 않았는가"로 판단한다
    return [b.text() for b in (view.login_button, view.cancel_button, view.retry_button) if not b.isHidden()]

class LoginViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self): self.view = LoginView()
    def test_config_needed_shows_button_and_hides_login(self):
        view = LoginView(); got = []; view.config_requested.connect(lambda: got.append(1))
        self.assertTrue(view.config_button.isHidden())
        view.show_config_needed("설정 파일이 없습니다.")
        self.assertEqual(view.config_button.text(), "설정 파일 가져오기")
        self.assertFalse(view.config_button.isHidden()); self.assertTrue(view.login_button.isHidden())
        view.config_button.click(); self.assertEqual(got, [1])
        view.set_state("signed_out")
        self.assertTrue(view.config_button.isHidden()); self.assertFalse(view.login_button.isHidden())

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
