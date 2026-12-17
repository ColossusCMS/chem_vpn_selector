import platform

from PySide6.QtCore import Qt, Signal, Slot, qVersion
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QGroupBox, QHBoxLayout, QLabel, QListWidget, QMainWindow, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from gsheet_desktop.ui.login_view import LoginView


class MainWindow(QMainWindow):
    # 창은 사용자가 한 동작만 알린다. 알림을 보낼 방법은 app.py에서 연결한다.
    hidden_to_tray = Signal()
    info_demo_requested = Signal()
    ask_demo_requested = Signal()
    login_requested = Signal()
    login_cancel_requested = Signal()
    login_retry_requested = Signal()
    logout_requested = Signal()

    def __init__(self, close_to_tray: bool = False):
        super().__init__()
        self._close_to_tray = close_to_tray
        self.setWindowTitle("서버 현황")
        # 처음 크기만 정해 두면 사용자가 나중에 자유롭게 창 크기를 바꿀 수 있다.
        self.resize(900, 600)

        # QStackedWidget은 여러 화면을 겹쳐 두고 한 번에 하나만 보여 준다.
        # 로그인 화면을 먼저 넣어 계정 확인 전에는 본문이 잠깐이라도 보이지 않게 한다.
        self._pages = QStackedWidget()
        self.setCentralWidget(self._pages)
        self.login_view = LoginView()
        self._pages.addWidget(self.login_view)
        self.login_view.login_requested.connect(self.login_requested)
        self.login_view.cancel_requested.connect(self.login_cancel_requested)
        self.login_view.retry_requested.connect(self.login_retry_requested)

        self._content = QWidget()
        self._pages.addWidget(self._content)
        layout = QVBoxLayout(self._content)
        layout.setContentsMargins(40, 40, 40, 40)

        account = QHBoxLayout()
        self.account_label = QLabel()
        self.account_label.setTextFormat(Qt.PlainText)
        self.logout_button = QPushButton("로그아웃")
        self.logout_button.clicked.connect(self.logout_requested)
        account.addWidget(self.account_label, 1)
        account.addWidget(self.logout_button)
        layout.addLayout(account)

        # 운영체제의 기본 글꼴을 유지하면서 제목만 강조한다.
        title = QLabel("3단계: 구글 로그인")
        font = title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.5)
        title.setFont(font)
        layout.addWidget(title)

        # 소스와 exe가 같은 환경에서 실행되는지 비교할 수 있게 실제 버전을 읽는다.
        self.status_label = QLabel(
            f"Python {platform.python_version()} · Qt {qVersion()} 에서 실행 중입니다."
        )
        layout.addWidget(self.status_label)

        # 실제 시트가 없어도 두 종류의 알림을 시험할 수 있게 한다.
        # 4단계에서 현황 화면이 들어오면 이 시험 영역은 지운다.
        layout.addSpacing(16)
        demo = QGroupBox("2단계 시험")
        buttons = QHBoxLayout(demo)
        self.info_button = QPushButton("정보 알림 보내기")
        self.ask_button = QPushButton("응답 팝업 띄우기")
        self.info_button.clicked.connect(self.info_demo_requested)
        self.ask_button.clicked.connect(self.ask_demo_requested)
        buttons.addWidget(self.info_button)
        buttons.addWidget(self.ask_button)
        layout.addWidget(demo)

        layout.addSpacing(12)
        history = QGroupBox("알림")
        entries = QVBoxLayout(history)
        self.history_list = QListWidget()
        entries.addWidget(self.history_list)
        layout.addWidget(history, 1)

    def show_account_state(self, state: str, email: str | None) -> None:
        # 본문으로 전환할 때도 로그인 화면이 이전 시도의 주소를 버리도록 알린다.
        self.login_view.set_state(state)
        if state == "signed_in":
            self.account_label.setText(f"로그인됨: {email}")
            self._pages.setCurrentWidget(self._content)
        else:
            self.account_label.clear()
            self._pages.setCurrentWidget(self.login_view)

    @Slot(str)
    def show_login_url(self, url: str) -> None:
        self.login_view.set_login_url(url)

    def show_login_message(self, text: str) -> None:
        self.login_view.set_message(text)

    def add_history(self, time_text: str, text: str) -> None:
        # 계속 켜 두어도 목록이 무한히 커지지 않도록 가장 오래된 줄을 뺀다.
        self.history_list.insertItem(0, f"{time_text}  {text}")
        if self.history_list.count() > 100:
            self.history_list.takeItem(100)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._close_to_tray:
            # 다시 열 수 있는 트레이가 없으면 창을 닫아 프로그램을 끝낸다.
            super().closeEvent(event)
            return
        event.ignore()
        self.hide()
        self.hidden_to_tray.emit()

    def show_and_raise(self) -> None:
        # 최소화만 풀어 이전에 최대화했던 상태는 유지한다.
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
