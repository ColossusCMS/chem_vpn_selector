import sys

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from gsheet_desktop import APP_TITLE


ICON_SIZES = (16, 20, 24, 32, 48, 64, 256)
# 배포 파일과 트레이에서 같은 앱을 알아볼 수 있도록 화면 테마와 색을 공유하지 않는다.
GRADIENT_START, GRADIENT_END = "#227EFA", "#1338A2"
BLUE, BLUE_DOWN, PAPER = "#245BD6", "#113D9D", "#FFFFFF"
NODE, ALERT_DOT = "#62F0D3", "#EB303F"


def draw_icon(size: int, pending: bool = False) -> QPixmap:
    # 창과 트레이, 배포 파일이 같은 64단위 도형을 공유한다.
    image = QPixmap(size, size)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(size / 64, size / 64)
        painter.setPen(Qt.NoPen)
        background = QLinearGradient(14, 2, 46, 62)
        background.setColorAt(0, QColor(GRADIENT_START))
        background.setColorAt(1, QColor(GRADIENT_END))
        painter.setBrush(background)
        painter.drawEllipse(QRectF(1, 1, 62, 62))

        def box(color: str, x: float, y: float, w: float, h: float, radius: float) -> None:
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

        # 트레이에서 가는 선이 흐려지지 않도록 가운데 회선을 조금 넓힌다.
        line = 6 if size == 16 else 4
        box(PAPER, 32 - line / 2, 31, line, 15, 1)
        box(PAPER, 16, 44, 32, 4, 2)
        # 작은 서버 두 단은 실제 픽셀 경계에 맞추고 오른쪽 장식선을 생략한다.
        if size in (16, 20, 24):
            unit = 64 / size
            top, height = {16: (3, 2), 20: (4, 3), 24: (4, 4)}[size]
            for y in (top, top + height + 1):
                box(PAPER, top * unit, y * unit, (size - 2 * top) * unit, height * unit, 3)
                box(BLUE_DOWN, (top + 1) * unit, (y + height / 2) * unit - 3, 6, 6, 3)
        else:
            for y in (12, 25):
                box(PAPER, 14, y, 36, 10, 3)
                box(BLUE_DOWN, 18, y + 2.5, 5, 5, 2.5)
                box(BLUE, 35, y + 3.5, 10, 3, 1.5)
        for x in (18, 46):
            box(NODE, x - 5, 41, 10, 10, 5)

        if pending:
            # 흰 경계를 최소 한 픽셀 남겨 빨간 점이 작은 크기에서도 보이게 한다.
            painter.setPen(QPen(QColor(PAPER), max(2, 64 / size)))
            painter.setBrush(QColor(ALERT_DOT))
            painter.drawEllipse(QRectF(41, 1, 22, 22))
    return image


def make_icon(pending: bool) -> QIcon:
    # 100·125·150% 트레이에는 각각 16·20·24px 원본을 제공한다.
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(draw_icon(size, pending))
    return icon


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
        self.setToolTip(f"{APP_TITLE} — 응답 대기 중" if pending else APP_TITLE)

    def is_pending(self) -> bool:
        return self._pending

    def notify(self, title: str, text: str) -> None:
        # 응답 버튼은 자체 팝업이 맡고 OS 알림에는 제목과 내용만 보낸다.
        self.showMessage(title, text)
