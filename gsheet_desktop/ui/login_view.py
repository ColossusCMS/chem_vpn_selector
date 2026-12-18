from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout, QWidget

from gsheet_desktop.ui import theme


class LoginView(QWidget):
    config_requested = Signal()
    login_requested = Signal()
    cancel_requested = Signal()
    retry_requested = Signal()

    def __init__(self):
        super().__init__()
        self._signing_in = False
        self._login_url = ""
        # 양쪽의 여유 공간이 늘어나게 해 창 크기가 달라져도 안내와 버튼을 가운데 둔다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*theme.LOGIN_MARGINS)
        layout.setSpacing(theme.LOGIN_GAP)
        layout.addStretch()
        self.guide_label = QLabel()
        self.guide_label.setObjectName("guide")
        self.guide_label.setAlignment(Qt.AlignCenter)
        self.guide_label.setWordWrap(True)
        layout.addWidget(self.guide_label)

        self.config_button = QPushButton("설정 파일 가져오기")
        self.login_button = QPushButton("구글 계정으로 로그인")
        self.copy_button = QPushButton("로그인 주소 복사")
        self.cancel_button = QPushButton("취소")
        self.retry_button = QPushButton("다시 시도")
        for button in (self.config_button, self.login_button, self.retry_button):
            button.setProperty("variant", "primary")
        for button in (self.config_button, self.login_button, self.copy_button,
                       self.cancel_button, self.retry_button):
            button.setMinimumSize(*theme.LOGIN_SIZE)
            layout.addWidget(button, alignment=Qt.AlignCenter)
        # 화면은 요청만 전달한다. 브라우저를 여는 일과 취소 처리는 Account가 맡는다.
        self.config_button.clicked.connect(self.config_requested)
        self.login_button.clicked.connect(self.login_requested)
        self.copy_button.clicked.connect(self._copy_login_url)
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.retry_button.clicked.connect(self.retry_requested)

        # 경로나 오류 문구가 HTML로 해석되지 않도록 일반 텍스트로만 표시한다.
        self.message_label = QLabel()
        self.message_label.setObjectName("secondary")
        self.message_label.setTextFormat(Qt.PlainText)
        self.message_label.setWordWrap(True)
        self.message_label.setAlignment(Qt.AlignCenter)
        self.message_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.message_label)
        layout.addStretch()
        self.set_message("")
        self.set_state("signed_out")

    def show_config_needed(self, text: str) -> None:
        # 설정을 읽기 전에는 로그인에 필요한 정보가 없으므로 파일 선택만 제공한다.
        self.set_state("signed_out")
        self.guide_label.setTextFormat(Qt.PlainText)
        self.guide_label.setText(text)
        self.set_message("")
        self.login_button.hide()
        self.config_button.show()

    def set_state(self, state: str) -> None:
        guides = {
            "signed_out": "구글 계정으로 로그인해 주세요.",
            "signing_in": "브라우저에서 로그인을 진행해 주세요.",
            "restoring": "로그인 정보를 확인하는 중입니다…",
            "offline": "구글에 연결하지 못했습니다.",
        }
        # 주소는 이번 로그인 시도에만 유효하다. 성공하거나 취소하면 안내도 함께 지운다.
        if self._signing_in or state in ("signing_in", "restoring"):
            self.set_message("")
        self._signing_in = state == "signing_in"
        if not self._signing_in:
            self.set_login_url("")
        self.guide_label.setText(guides.get(state, ""))
        self.config_button.hide()
        self.login_button.setVisible(state == "signed_out")
        self.cancel_button.setVisible(self._signing_in)
        self.retry_button.setVisible(state == "offline")

    def set_message(self, text: str) -> None:
        self.message_label.setText(text)
        self.message_label.setVisible(bool(text))

    def set_login_url(self, url: str) -> None:
        # 취소한 뒤에 작업 스레드의 신호가 도착해도 이전 주소를 보관하지 않는다.
        self._login_url = url if self._signing_in else ""
        self.copy_button.setVisible(bool(self._login_url))

    def _copy_login_url(self) -> None:
        if self._login_url:
            QApplication.clipboard().setText(self._login_url)
            self.set_message("주소를 복사했습니다. 원하는 브라우저의 주소창에 붙여 넣어 주세요.")
