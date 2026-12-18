import math
import sys
import time
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from gsheet_desktop.ui import theme


# 질문을 띄운 뒤에 다른 곳에서 선택지나 제한 시간을 바꾸지 못하게 한다.
@dataclass(frozen=True)
class PopupRequest:
    request_id: str
    title: str
    message: str
    choices: tuple[str, str]
    timeout_seconds: int


def format_remaining(seconds: float) -> str:
    # 1초가 조금이라도 남아 있으면 아직 답할 수 있으므로 올림한다.
    minutes, seconds_left = divmod(max(0, math.ceil(seconds)), 60)
    return f"{minutes}:{seconds_left:02d}"


def popup_position(available: QRect, size: QSize, platform_name: str) -> QPoint:
    # 모니터마다 시작 좌표가 다르고 작업 표시줄이 위나 옆에 있을 수도 있다.
    x = available.x() + available.width() - size.width() - 16
    y = available.y() + 16
    if platform_name != "darwin":
        y = available.y() + available.height() - size.height() - 16
    return QPoint(x, y)


class _Question(QWidget):
    """질문마다 마감 시각과 남은 시간 표시를 함께 보관한다."""

    def __init__(self, request: PopupRequest, now: float, choose):
        super().__init__()
        self.deadline = now + request.timeout_seconds
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*theme.QUESTION_MARGINS)
        layout.setSpacing(theme.GAP)

        # 첫 질문이 사라지면 다음 질문의 구분선도 숨겨야 한다.
        self.separator = QFrame()
        self.separator.setObjectName("separator")
        self.separator.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(self.separator)

        title = QLabel(request.title)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setObjectName("heading")
        layout.addWidget(title)

        message = QLabel(request.message)
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setWordWrap(True)
        layout.addWidget(message)
        self.remaining = QLabel()
        self.remaining.setObjectName("remaining")
        self.update_remaining(now)
        layout.addWidget(self.remaining)

        buttons = QHBoxLayout()
        for index, choice in enumerate(request.choices):
            button = QPushButton(choice)
            button.setProperty("variant", "primary" if index == 0 else theme.action_variant(choice))
            # 신호는 버튼이 알리는 사건이고 슬롯은 그때 실행할 함수다.
            # partial로 각 버튼을 만들 때의 질문과 답을 기억해 둔다.
            button.clicked.connect(partial(choose, request.request_id, choice))
            buttons.addWidget(button)
        layout.addLayout(buttons)

    def update_remaining(self, now: float) -> None:
        self.remaining.setText(f"남은 시간 {format_remaining(self.deadline - now)}")


class PopupWindow(QWidget):
    answered = Signal(str, str)
    expired = Signal(str)
    count_changed = Signal(int)

    def __init__(self):
        # Tool은 작업 표시줄에 별도 창을 만들지 않는다. 테두리를 없애고
        # 다른 창 위에 두되, 글을 쓰던 프로그램의 키보드 입력은 그대로 둔다.
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        if sys.platform == "darwin":
            # macOS는 다른 앱을 선택하면 기본적으로 도구 창을 숨긴다.
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)

        self._questions: dict[str, _Question] = {}
        # 질문이 화면보다 많아져도 스크롤해서 모든 버튼을 누를 수 있게 한다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._scroll = QScrollArea()
        self._scroll.setObjectName("questions")
        self._scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("questionList")
        self._stack = QVBoxLayout(content)
        self._stack.setContentsMargins(*theme.POPUP_MARGINS)
        self._stack.setSpacing(0)
        self._scroll.setWidget(content)
        layout.addWidget(self._scroll)

        # QTimer는 tkinter의 after처럼 이벤트 루프를 멈추지 않고 함수를 부른다.
        # 모든 질문이 타이머 하나를 공유하며 질문이 없을 때는 깨우지 않는다.
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self.tick)

    def add_request(self, request: PopupRequest, now: float | None = None) -> None:
        if request.request_id in self._questions:
            return
        if now is None:
            now = time.monotonic()
        question = _Question(request, now, self.choose)
        self._questions[request.request_id] = question
        self._stack.addWidget(question)
        question.show()
        if not self._timer.isActive():
            self._timer.start()
        self._refresh()

    def remove_request(self, request_id: str) -> None:
        question = self._questions.pop(request_id, None)
        if question is None:
            return
        self._stack.removeWidget(question)
        question.hide()
        # 버튼의 클릭 처리가 끝난 뒤에 Qt가 위젯을 정리하도록 맡긴다.
        question.deleteLater()
        self._refresh()

    def _refresh(self) -> None:
        if not self._questions:
            self._timer.stop()
            self.hide()
        else:
            for index, question in enumerate(self._questions.values()):
                question.separator.setVisible(index > 0)
            # availableGeometry는 작업 표시줄과 메뉴 막대를 뺀 영역이다.
            area = QApplication.primaryScreen().availableGeometry()
            width = min(340, area.width() - 32)
            # 테두리 두께는 운영체제와 테마에 따라 달라진다. 양쪽을 포함해야
            # 질문이 한 건뿐일 때 불필요한 스크롤 막대가 생기지 않는다.
            border = 2 * self._scroll.frameWidth()
            self._stack.invalidate()
            height = self._stack.heightForWidth(width - border) + border
            self.resize(width, min(height, area.height() - 32))
            self.move(popup_position(area, self.size(), sys.platform))
            self.show()
        self.count_changed.emit(len(self._questions))

    def request_ids(self) -> list[str]:
        return list(self._questions)

    def choose(self, request_id: str, choice: str) -> None:
        if request_id in self._questions:
            self.remove_request(request_id)
            self.answered.emit(request_id, choice)

    def tick(self, now: float | None = None) -> None:
        # 시스템 시각을 바꾸거나 타이머가 늦게 울려도 마감까지의 차이를 다시 계산한다.
        if now is None:
            now = time.monotonic()
        # 만료 처리 중 원본에서 질문이 빠지므로 ID 목록을 복사해서 순회한다.
        for request_id in self.request_ids():
            question = self._questions.get(request_id)
            if question is None:
                continue
            if now >= question.deadline:
                self.remove_request(request_id)
                self.expired.emit(request_id)
            else:
                question.update_remaining(now)
