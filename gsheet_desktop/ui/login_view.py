from pathlib import Path

from PySide6.QtCore import QSizeF, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QTextOption
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

from gsheet_desktop.ui import theme


class LoginView(QWidget):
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
        layout.addStretch(1)
        self.guide_label = QLabel()
        self.guide_label.setObjectName("guide")
        self.guide_label.setTextFormat(Qt.PlainText)
        self.guide_label.setAlignment(Qt.AlignCenter)
        self.guide_label.setWordWrap(True)
        layout.addWidget(self.guide_label)

        self.config_area = self._make_config_area()
        layout.addWidget(self.config_area, alignment=Qt.AlignHCenter)
        self.login_button = QPushButton("구글 계정으로 로그인")
        self.copy_button = QPushButton("로그인 주소 복사")
        self.cancel_button = QPushButton("취소")
        self.retry_button = QPushButton("다시 시도")
        for button in (self.login_button, self.retry_button):
            button.setProperty("variant", "primary")
        for button in (self.login_button, self.copy_button, self.cancel_button, self.retry_button):
            button.setMinimumSize(*theme.LOGIN_SIZE)
            layout.addWidget(button, alignment=Qt.AlignCenter)
        # 화면은 요청만 전달한다. 브라우저를 여는 일과 취소 처리는 Account가 맡는다.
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
        layout.addStretch(1)
        self.set_message("")
        self.set_state("signed_out")

    def _make_config_area(self) -> QWidget:
        area = QWidget()
        area.setFixedWidth(theme.CONFIG_WIDTH)
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.LOGIN_GAP)
        self.config_hint = QLabel()
        self.config_hint.setObjectName("configHint")
        self.config_hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.config_hint)

        # 공백 없는 긴 경로도 화면에서만 줄을 나눠 복사한 경로에는 개행이 섞이지 않는다.
        self.config_path = QTextEdit()
        self.config_path.setObjectName("configPath")
        self.config_path.setReadOnly(True)
        self.config_path.setWordWrapMode(QTextOption.WrapAnywhere)
        self.config_path.document().setDocumentMargin(0)
        self.config_path.document().documentLayout().documentSizeChanged.connect(self._fit_path)
        layout.addWidget(self.config_path)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.folder_button = QPushButton("폴더 열기")
        self.folder_button.clicked.connect(lambda: QDesktopServices.openUrl(self._folder_url))
        self.recheck_button = QPushButton("다시 확인")
        self.recheck_button.setProperty("variant", "primary")
        self.recheck_button.clicked.connect(self.retry_requested)
        for button in (self.folder_button, self.recheck_button):
            button.setMinimumSize(*theme.LOGIN_SIZE)
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        return area

    def _fit_path(self, size: QSizeF) -> None:
        # 아주 긴 경로는 버튼이 창 아래로 밀리지 않도록 경로 안에서 스크롤한다.
        margins = self.config_path.contentsMargins()
        height = size.toSize().height() + margins.top() + margins.bottom()
        self.config_path.setFixedHeight(min(height, theme.CONFIG_PATH_MAX_HEIGHT))

    def show_config_needed(self, path: Path, error: str = "") -> None:
        # 파일이 없으면 넣을 폴더를, 오류가 있으면 수정할 파일을 알려 준다.
        self.set_state("signed_out")
        self.set_message("")
        self.login_button.hide()
        self.guide_label.setText(error or "설정 파일(config.json)을 찾지 못했습니다.")
        self.config_hint.setText(
            "아래 파일을 수정한 뒤 '다시 확인'을 눌러 주세요." if error else
            "아래 폴더에 config.json을 넣은 뒤 '다시 확인'을 눌러 주세요."
        )
        self._folder_url = QUrl.fromLocalFile(str(path.parent))
        self.config_path.setPlainText(str(path if error else path.parent))
        self.config_path.setAlignment(Qt.AlignCenter)
        self.config_area.show()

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
        self.config_area.hide()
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
