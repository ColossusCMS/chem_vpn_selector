"""버튼에 쓰는 선 아이콘을 외부 파일 없이 같은 좌표계에서 그린다."""

from math import cos, pi, sin

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QStyle, QStyleOptionButton, QStylePainter

from gsheet_desktop.ui import theme


def _refresh(painter: QPainter) -> None:
    # 원과 화살촉 사이에 틈을 남겨 작은 크기에서도 회전 방향이 보이게 한다.
    painter.drawArc(QRectF(2, 2, 12, 12), -20 * 16, -318 * 16)
    painter.drawPolyline([QPointF(10, 5.75), QPointF(13.75, 5.75), QPointF(13.75, 2)])


def _settings(painter: QPainter) -> None:
    # 한 톱니의 양쪽 골과 끝을 여덟 번 반복해 굵기가 일정한 외곽선을 만든다.
    path = QPainterPath()
    for tooth in range(8):
        for offset, radius in ((-0.32, 5.2), (-0.16, 6.8), (0.16, 6.8), (0.32, 5.2)):
            angle = (tooth + offset) * pi / 4
            point = QPointF(8 + radius * cos(angle), 8 + radius * sin(angle))
            if path.elementCount() == 0:
                path.moveTo(point)
            else:
                path.lineTo(point)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawEllipse(QPointF(8, 8), 2.2, 2.2)


def _logout(painter: QPainter) -> None:
    door = QPainterPath(QPointF(8, 3.5))
    door.lineTo(8, 2)
    door.lineTo(3.5, 2)
    door.quadTo(2, 2, 2, 3.5)
    door.lineTo(2, 12.5)
    door.quadTo(2, 14, 3.5, 14)
    door.lineTo(8, 14)
    door.lineTo(8, 12.5)
    painter.drawPath(door)
    painter.drawLine(QPointF(6, 8), QPointF(14, 8))
    painter.drawPolyline([QPointF(11, 5), QPointF(14, 8), QPointF(11, 11)])


def _spinner(painter: QPainter) -> None:
    # 작은 아이콘에서도 회전 방향이 보이도록 원의 1/4을 비운다.
    painter.drawArc(QRectF(2, 2, 12, 12), 20 * 16, 270 * 16)


_DRAW = {"refresh": _refresh, "settings": _settings, "logout": _logout, "spinner": _spinner}


def _pixmap(name: str, pixels: int, color: str, angle: int = 0) -> QPixmap:
    image = QPixmap(pixels, pixels)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(pixels / 16, pixels / 16)
        painter.translate(8, 8)
        painter.rotate(angle)
        painter.translate(-8, -8)
        painter.setPen(QPen(QColor(color), theme.ICON_STROKE, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        _DRAW[name](painter)
    return image


def _frame(name: str, color: str, angle: int, scale: float) -> QPixmap:
    # 매번 원본 좌표에서 그려 회전한 그림을 다시 돌릴 때 생기는 흐림을 피한다.
    image = _pixmap(name, round(theme.ICON_SIZE * scale), color, angle)
    image.setDevicePixelRatio(scale)
    return image


class ProcessingLabel(QLabel):
    def __init__(self):
        super().__init__("처리 중…")
        self.setObjectName("processing")
        self.angle = 0
        self.setContentsMargins(theme.ICON_SIZE + theme.TIGHT, 0, 0, 0)
        # 표시가 사라질 때 인사말과 마지막 조회 시각이 움직이지 않게 한다.
        policy = self.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.setSizePolicy(policy)
        self.hide()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        image = _frame("spinner", theme.current.primary_hover, self.angle, self.devicePixelRatioF())
        with QPainter(self) as painter:
            painter.drawPixmap(0, (self.height() - theme.ICON_SIZE) // 2, image)


class ActionButton(QPushButton):
    angle: int | None = None

    def paintEvent(self, event) -> None:
        if self.angle is None:
            super().paintEvent(event)
            return
        # 실제 입력은 잠근 채 그릴 때만 평상시 색을 쓴다. setIcon을 쓰면 버튼의
        # 권장 너비가 바뀌어 옆 버튼이나 사유 입력 칸까지 움직일 수 있다.
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.state |= QStyle.State_Enabled
        option.state &= ~(QStyle.State_MouseOver | QStyle.State_Sunken | QStyle.State_HasFocus)
        color = theme.action_text_color(self.property("variant"))
        option.icon = QIcon(_frame("spinner", color, self.angle, self.devicePixelRatioF()))
        option.iconSize = QSize(theme.ICON_SIZE, theme.ICON_SIZE)
        with QStylePainter(self) as painter:
            painter.drawControl(QStyle.CE_PushButton, option)


def button_icon(name: str, color: str) -> QIcon:
    # Qt가 화면에 맞는 원본을 고르도록 100·125·150·200%에서 직접 그린다.
    # 비활성 색도 지정해 어두운 OS의 기본 아이콘 효과가 섞이지 않게 한다.
    icon = QIcon()
    for scale in (1, 1.25, 1.5, 2):
        pixels = round(theme.ICON_SIZE * scale)
        image = _pixmap(name, pixels, color)
        icon.addPixmap(image, QIcon.Normal)
        icon.addPixmap(image, QIcon.Active)
        icon.addPixmap(_pixmap(name, pixels, theme.current.muted), QIcon.Disabled)
    return icon


class IconButton(QPushButton):
    angle: int | None = None

    def __init__(self, text: str, name: str):
        super().__init__(text)
        self._name = name
        self.refresh_icon()
        self.setIconSize(QSize(theme.ICON_SIZE, theme.ICON_SIZE))

    def refresh_icon(self) -> None:
        # 미리 그린 아이콘은 스타일시트만 바꿔도 원래 색이 남는다.
        self._hover_icon = button_icon(self._name, theme.current.primary_hover)
        self.setIcon(button_icon(self._name, theme.current.ink))

    def initStyleOption(self, option: QStyleOptionButton) -> None:
        super().initStyleOption(option)
        # Qt는 키보드 포커스에도 Active를 쓴다. 글자처럼 마우스가 올라온
        # 동안에만 강조색을 쓰도록 그리는 순간의 아이콘만 바꾼다.
        hover = self.underMouse() and self.isEnabled()
        if self.angle is not None:
            color = theme.current.primary_hover if hover else theme.current.ink
            option.icon = QIcon(_frame("refresh", color, self.angle, self.devicePixelRatioF()))
        elif hover:
            option.icon = self._hover_icon
