import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def make_icon(pending: bool) -> QIcon:
    # 작은 트레이 아이콘도 고배율 화면에서 선명하도록 크게 그려 Qt가 줄이게 한다.
    image = QPixmap(64, 64)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#1763B6"))
    painter.drawRoundedRect(2, 2, 60, 60, 14, 14)

    font = painter.font()
    font.setPixelSize(44)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(Qt.white)
    painter.drawText(image.rect(), Qt.AlignCenter, "S")
    if pending:
        # 흰 테두리를 두어 빨간 점과 파란 바탕이 작은 크기에서도 구분되게 한다.
        painter.setBrush(QColor("#EB303F"))
        painter.drawEllipse(41, 1, 22, 22)
    painter.end()
    return QIcon(image)


class TrayIcon(QSystemTrayIcon):
    # 트레이는 창이 숨어 있어도 작업 표시줄(macOS는 메뉴 막대)에 남는 아이콘이다.
    # 창을 직접 다루지 않고 사용자가 요청한 동작만 앱에 알린다.
    open_requested = Signal()
    quit_requested = Signal()

    def __init__(self):
        super().__init__()
        self.set_pending(False)

        # setContextMenu는 메뉴의 수명을 관리하지 않으므로 직접 보관한다.
        self._menu = QMenu()
        self.open_action = self._menu.addAction("열기")
        self.quit_action = self._menu.addAction("종료")
        self.setContextMenu(self._menu)
        self.open_action.triggered.connect(self.open_requested)
        self.quit_action.triggered.connect(self.quit_requested)
        self.messageClicked.connect(self.open_requested)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # macOS의 메뉴 막대 클릭과 Windows의 오른쪽 클릭은 메뉴만 연다.
        click = QSystemTrayIcon.ActivationReason
        if sys.platform != "darwin" and reason in (click.Trigger, click.DoubleClick):
            self.open_requested.emit()

    def set_pending(self, pending: bool) -> None:
        self._pending = pending
        self.setIcon(make_icon(pending))
        self.setToolTip("서버 현황 — 응답 대기 중" if pending else "서버 현황")

    def is_pending(self) -> bool:
        return self._pending

    def notify(self, title: str, text: str) -> None:
        # 응답 버튼은 자체 팝업이 맡고 OS 알림에는 제목과 내용만 보낸다.
        self.showMessage(title, text)
