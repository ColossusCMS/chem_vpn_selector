"""서버 현황판의 밝은 테마. 화면은 각 요소의 역할만 알려 준다."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStyle, QStyleFactory, QTableWidgetItem, QWidget

from gsheet_desktop.board import STATUS_FREE, STATUS_IN_USE

# 넓은 바탕은 푸른 회색으로 낮추고, 읽거나 입력할 곳만 흰색으로 띄운다.
CANVAS, PAPER, STRIPE = "#F3F6FB", "#FFFFFF", "#F8FAFE"
INK, SECONDARY, MUTED = "#192B46", "#52657E", "#627089"
LINE, EDGE, HEADER = "#D6DFEC", "#B2C2D9", "#EAF0F8"
CHECK_EDGE, SELECT_EDGE = "#8699B6", "#8FB3F1"

# 파랑은 내 작업과 실행, 초록은 빈 서버, 주황은 시간이 걸리거나 확인할 상황이다.
BLUE, BLUE_HOVER, BLUE_DOWN = "#245BD6", "#194DBF", "#113D9D"
TINT, SELECTED, FOCUS = "#ECF3FF", "#DBE9FF", "#0A306F"
FREE, OCCUPIED = "#007456", "#92500E"
WARNING_BG, WARNING_EDGE = "#FFF6DE", "#EAA742"
# 종료와 취소는 버튼이 반복되어도 빨간 면이 표를 채우지 않게 한다.
DANGER, ROSE, ROSE_EDGE = "#AB3047", "#FFF6F6", "#EAB9C1"

# Qt의 논리 픽셀이라 화면 배율을 따른다. 글꼴 종류는 OS가 고른 한글 글꼴을 살린다.
BODY, SMALL, TITLE, CARD_TITLE, GUIDE, LOGIN_BUTTON = 13, 12, 15, 20, 21, 14
CONTROL_RADIUS, PANEL_RADIUS = 6, 10
TIGHT, GAP = 4, 8
# 창이 작아도 제목 표시줄과 작업 표시줄 사이에 여유가 남도록 축별로 제한한다.
# 다섯 줄 카드 아래에 서버 여덟 줄과 알림 열 줄이 들어가는 기본 높이다.
WINDOW_SIZE, SCREEN_PERCENT = (1100, 1066), 90
MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT = 800, 432
BOARD_MARGINS, BOARD_GAP = (20, 15, 20, 15), 7
COMPACT_MARGINS, COMPACT_GAP = (12, 4, 12, 4), 3
# 낮은 창은 카드 여백을, 긴 사유 머리글이 잘릴 폭에서는 다른 열의 여백을 줄인다.
COMPACT_HEIGHT, COMPACT_WIDTH = 570, 1000
# 윗줄에만 숨 쉴 공간을 더하고 표와 카드 크기는 유지한다.
GREETING_TEXT, ACCOUNT_PADDING = 14, 3
TOOL_SIZE = (106, 36)
ICON_SIZE, ICON_STROKE = 16, 1.5
# 약 1초에 한 바퀴 돈다. 수동 조회는 결과가 유실돼도 멈추도록 상한을 둔다.
SPIN_INTERVAL_MS, SPIN_STEP = 80, 30
REFRESH_LIMIT_SECONDS = 60
# 기본 창에서 카드 세 장이 한 줄에 들어가고, 작은 화면에서도 다섯 줄을 유지한다.
CARD_WIDTH, CARD_HEIGHT, CARD_GAP, CARD_INSET = 336, 188, 12, 8
CARD_MARGINS, COMPACT_CARD_MARGINS = (15, 12, 15, 12), (15, 6, 15, 6)
COMPACT_CARD_HEIGHT, COMPACT_CARD_GAP = 166, 2
CARD_CONTROL_HEIGHT, SAVE_WIDTH = 32, 62
# 사유 저장 직후 아래쪽의 사용 완료를 잘못 누르지 않도록 여백을 더 둔다.
FINISH_GAP = 10
EMPTY_TEXT = 16
# 보통 여섯 대를 한눈에 읽도록 간격을 벌리고, 여덟 줄을 넘는 공간은 알림에 준다.
ROW_HEIGHT, VISIBLE_ROWS, HISTORY_MIN_HEIGHT = 48, 8, 28
CELL_TEXT, HEADER_TEXT, ACTION_TEXT = 15, 14, 14
# 굵은 한글 10자와 셀 여백이 약 166px이다. 170px이면 기본 창에서 사유 제목도 들어간다.
COLUMN_WIDTHS = (170, 98, 88, 186, None, 94, 224)
SERVER_ASCII_LIMIT, SERVER_NAME_LIMIT = 16, 10
# 노트북에서 배율을 높여도 두 동작 버튼과 전체 시각이 남도록 열 여백을 먼저 줄인다.
COMPACT_COLUMNS = (78, 86, 68, 174, None, 80, 216)
REASON_SPACE = 96
ACTION_MARGINS, ACTION_GAP = (6, 6, 10, 6), 8
LOGIN_SIZE, LOGIN_GAP = (232, 44), 20
LOGIN_MARGINS = (32, 32, 32, 32)
SETTINGS_WIDTH, SETTINGS_GAP, FIELD_GAP = 400, 18, 12
SETTINGS_MARGINS = (24, 22, 24, 22)
SPIN_SIZE, DIALOG_SIZE = (134, 34), (84, 34)
QUESTION_MARGINS, POPUP_MARGINS = (18, 10, 18, 10), (0, 6, 0, 6)


def action_variant(label: str) -> str:
    if label in ("사용 완료", "예약 취소", "사용 종료"):
        return "danger"
    if label == "사용 시작":
        return "primary"
    if label == "예약":
        return "accent"
    return "normal"


def action_text_color(variant: str) -> str:
    return {"primary": PAPER, "accent": BLUE_HOVER, "danger": DANGER}.get(variant, INK)


def board_column_widths(width: int, name_width: int) -> tuple[int | None, ...]:
    # 폭이 넓은 영문자가 많을 때는 실제 글자 폭까지 늘리되 사유와 스크롤 막대 자리를 남긴다.
    minimum, *others = COMPACT_COLUMNS if width < COMPACT_WIDTH else COLUMN_WIDTHS
    available = width - sum(w for w in others if w is not None) - REASON_SPACE
    preferred = max(COLUMN_WIDTHS[0], name_width)
    return (max(minimum, min(preferred, available)), *others)


def style_board_item(item: QTableWidgetItem, column: int) -> None:
    # 표의 항목은 위젯이 아니어서 QSS로 열을 구분할 수 없다.
    # 기존 글자를 그대로 쓰고 굵기와 색만 더하면 행마다 위젯이 늘지 않는다.
    text = item.text()
    # 서버명과 사유는 왼쪽부터 읽고, 값이 없음을 나타내는 단독 '-'는 가운데 둔다.
    left = column in (0, 4) and text != "-"
    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter if left else Qt.AlignCenter)
    color = None
    if column == 0:
        color = INK
    elif column == 1:
        color = {STATUS_FREE: FREE, STATUS_IN_USE: OCCUPIED}.get(text)
    elif (column == 2 and text == "나") or (column == 5 and text.startswith("내가 ")):
        color = BLUE_HOVER
    if color:
        item.setForeground(QColor(color))
        font = item.font()
        font.setPixelSize(CELL_TEXT)
        font.setBold(True)
        item.setFont(font)


def use_fusion(*widgets: QWidget) -> None:
    # Windows 11의 긴 목록 여백과 OS별 숫자 화살표 차이는 이 위젯들에만
    # Qt 내장 스타일을 써서 맞춘다. 트레이 메뉴의 스타일은 교체하지 않는다.
    fusion = QApplication.instance().findChild(QStyle, "boardFusion")
    if fusion:
        for widget in widgets:
            widget.setStyle(fusion)


def apply_theme(app: QApplication) -> None:
    # 메뉴와 운영체제 스타일은 그대로 둔다. 창별로 밝은 기본색을 주어
    # 비활성 창이나 OS 어두운 모드에서도 배경과 글자가 함께 바뀌게 한다.
    fusion = QStyleFactory.create("Fusion")
    fusion.setParent(app)
    fusion.setObjectName("boardFusion")
    app.setStyleSheet(_STYLE)
    palette = QPalette()
    for role, color in (
        (QPalette.Window, CANVAS), (QPalette.WindowText, INK),
        (QPalette.Base, PAPER), (QPalette.AlternateBase, STRIPE), (QPalette.Text, INK),
        (QPalette.Button, PAPER), (QPalette.ButtonText, INK),
        (QPalette.Highlight, BLUE), (QPalette.HighlightedText, PAPER),
        (QPalette.PlaceholderText, MUTED), (QPalette.Accent, BLUE),
        (QPalette.Light, PAPER), (QPalette.Midlight, STRIPE), (QPalette.Mid, LINE),
        (QPalette.Dark, EDGE), (QPalette.Shadow, SECONDARY),
    ):
        palette.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(MUTED))
    for name in ("MainWindow", "SettingsDialog", "PopupWindow", "QTableWidget",
                 "QListWidget", "QLineEdit"):
        app.setPalette(palette, name)
    # Fusion은 Window 색으로 숫자 칸 외곽선을, Base 색으로 체크 표시 바탕을 만든다.
    palette.setColor(QPalette.Window, QColor(EDGE))
    palette.setColor(QPalette.Button, QColor(STRIPE))
    app.setPalette(palette, "QSpinBox")
    palette.setColor(QPalette.Base, QColor(SELECTED))
    app.setPalette(palette, "QCheckBox")


# 포커스와 누름은 테두리 두께와 위아래 여백을 맞바꿔 버튼 크기를 유지한다.
_STYLE = f"""
MainWindow, SettingsDialog, QScrollArea#boardArea, QWidget#boardBody {{
    background: {CANVAS}; border: none;
}}
QLabel, QCheckBox, QPushButton, QLineEdit, QSpinBox, QTableWidget, QListWidget {{
    font-size: {BODY}px; color: {INK};
}}
QLabel#heading {{ font-size: {TITLE}px; font-weight: bold; }}
QLabel#guide {{ font-size: {GUIDE}px; font-weight: bold; }}
QLabel#account {{ font-size: {GREETING_TEXT}px; font-weight: bold; color: {INK}; }}
QLabel#secondary {{ color: {SECONDARY}; }}
QLabel#processing {{ color: {BLUE_HOVER}; font-weight: bold; }}
QLabel#remaining {{ color: {OCCUPIED}; font-weight: bold; }}
QLabel#warning {{
    color: {OCCUPIED}; background: {WARNING_BG}; border: 1px solid {WARNING_EDGE};
    border-left: 4px solid {WARNING_EDGE}; border-radius: {CONTROL_RADIUS}px; padding: 8px 12px;
}}
QScrollArea#cardArea {{
    background: {PAPER}; border: 1px solid {LINE}; border-radius: {PANEL_RADIUS}px;
}}
QWidget#cardStrip {{ background: transparent; }}
QLabel#emptyCards {{ color: {SECONDARY}; font-size: {EMPTY_TEXT}px; }}
QFrame#serverCard {{
    background: {TINT}; border: 1px solid {SELECT_EDGE}; border-left: 4px solid {BLUE};
    border-radius: {PANEL_RADIUS}px;
}}
QFrame#serverCard QLabel#heading {{ color: {BLUE_HOVER}; font-size: {CARD_TITLE}px; }}
QLabel#reasonCaption {{ color: {SECONDARY}; font-weight: bold; font-size: {SMALL}px; }}
QLabel#queue {{
    font-weight: bold; color: {SECONDARY}; padding: 2px 8px;
    border: 1px solid transparent; border-radius: {PANEL_RADIUS}px;
}}
QLabel#queue[waiting="true"] {{
    color: {OCCUPIED}; background: {WARNING_BG}; border-color: {WARNING_EDGE};
}}
QLabel#settingsAccount {{
    font-weight: bold; color: {INK}; padding-bottom: 14px; border-bottom: 1px solid {LINE};
}}
QScrollArea#questions {{ border: 1px solid {EDGE}; background: {PAPER}; }}
QWidget#questionList {{ background: {PAPER}; }}
QFrame#separator {{ border: none; background: {LINE}; max-height: 1px; }}

QPushButton {{
    background: {PAPER}; border: 1px solid {EDGE}; border-radius: {CONTROL_RADIUS}px;
    font-weight: bold; padding: 5px 12px; outline: none;
}}
QPushButton:hover {{ background: {STRIPE}; border-color: {BLUE}; color: {BLUE_HOVER}; }}
QPushButton:pressed {{ background: {SELECTED}; }}
QPushButton[variant="primary"] {{ background: {BLUE}; color: {PAPER}; border-color: {BLUE}; }}
QPushButton[variant="primary"]:hover {{ background: {BLUE_HOVER}; border-color: {BLUE_DOWN}; }}
QPushButton[variant="primary"]:pressed {{ background: {BLUE_DOWN}; }}
QPushButton[variant="accent"] {{ background: {TINT}; color: {BLUE_HOVER}; border-color: {EDGE}; }}
QPushButton[variant="accent"]:hover {{ background: {SELECTED}; border-color: {BLUE}; }}
QPushButton[variant="accent"]:pressed {{ background: {EDGE}; color: {FOCUS}; }}
QPushButton[variant="danger"] {{ color: {DANGER}; background: {ROSE}; border-color: {ROSE_EDGE}; }}
QPushButton[variant="danger"]:hover {{ background: {PAPER}; border-color: {DANGER}; }}
QPushButton[variant="danger"]:pressed {{ background: {ROSE_EDGE}; color: {INK}; }}
QPushButton:enabled:hover {{ border-width: 2px; padding: 4px 11px; }}
QPushButton:enabled:focus {{ border: 3px solid {FOCUS}; padding: 3px 10px; }}
QPushButton:enabled:pressed {{ border-width: 2px; padding: 5px 11px 3px; }}
QPushButton:disabled, QPushButton[variant]:disabled {{
    background: {HEADER}; color: {MUTED}; border: 1px dashed {EDGE}; font-weight: normal;
}}
/* 표와 카드가 한꺼번에 잠겨도 점선이 반복되지 않게 한다. */
ActionButton[variant]:disabled {{ border: 1px solid {LINE}; }}
LoginView QPushButton {{ font-size: {LOGIN_BUTTON}px; border-radius: {PANEL_RADIUS}px; }}

QLineEdit {{
    background: {PAPER}; border: 1px solid {EDGE}; border-radius: {CONTROL_RADIUS}px;
    padding: 5px 8px; selection-background-color: {BLUE}; selection-color: {PAPER};
}}
QLineEdit:hover {{ border-color: {BLUE}; }}
QLineEdit:focus {{ border: 2px solid {BLUE}; padding: 4px 7px; }}
QSpinBox {{ padding-left: 6px; selection-background-color: {BLUE}; selection-color: {PAPER}; }}
QSpinBox:disabled {{ color: {MUTED}; background: {HEADER}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox:disabled {{ color: {MUTED}; }}
QCheckBox::indicator {{ width: 17px; height: 17px; }}
QCheckBox::indicator:unchecked {{
    width: 15px; height: 15px; background: {PAPER}; border: 1px solid {CHECK_EDGE}; border-radius: 4px;
}}
QCheckBox::indicator:unchecked:enabled:hover {{ border-color: {BLUE}; background: {SELECTED}; }}
QCheckBox::indicator:unchecked:disabled {{ border: 1px dashed {EDGE}; background: {HEADER}; }}
QCheckBox:checked:enabled {{ color: {BLUE_HOVER}; font-weight: bold; }}
QCheckBox:hover {{ color: {BLUE}; }}
QCheckBox:pressed {{ color: {FOCUS}; }}
QCheckBox:focus {{ color: {BLUE_DOWN}; text-decoration: underline; }}

QTableWidget, QListWidget {{
    background: {PAPER}; alternate-background-color: {STRIPE}; border: 1px solid {LINE};
    border-radius: {PANEL_RADIUS}px; selection-background-color: {SELECTED}; selection-color: {INK};
}}
QTableWidget:focus, QListWidget:focus {{ border-color: {BLUE}; }}
QTableWidget {{ font-size: {CELL_TEXT}px; border-top-left-radius: 0; border-top-right-radius: 0; }}
/* Qt가 말줄임 폭을 계산할 때도 그릴 때와 같은 글꼴을 쓰게 한다. */
QHeaderView {{ background: {HEADER}; font-weight: bold; font-size: {HEADER_TEXT}px; }}
QHeaderView::section {{
    background: {HEADER}; color: {SECONDARY};
    padding: 6px 0; border: none; border-bottom: 1px solid {LINE};
}}
QTableWidget::item {{ padding: 0 5px; border: none; border-bottom: 1px solid {HEADER}; }}
QListWidget::item {{ color: {SECONDARY}; padding: 3px 6px; border-bottom: 1px solid {HEADER}; }}
QTableWidget::item:selected, QListWidget::item:selected {{
    background: {SELECTED}; color: {INK};
    border-top: 2px solid {SELECT_EDGE}; border-bottom: 2px solid {SELECT_EDGE};
}}
QTableWidget QPushButton {{ font-size: {ACTION_TEXT}px; padding: 6px; }}
QTableWidget QPushButton:hover {{ padding: 5px; }}
QTableWidget QPushButton:pressed {{ padding: 6px 5px 4px; }}

QScrollBar {{ background: {CANVAS}; border: none; }}
QScrollBar:vertical {{ width: 12px; }}
QScrollBar:horizontal {{ height: 12px; }}
QScrollBar::handle {{ background: {EDGE}; border-radius: 4px; margin: 2px; }}
QScrollBar::handle:vertical {{ min-height: 28px; }}
QScrollBar::handle:horizontal {{ min-width: 28px; }}
QScrollBar::handle:hover {{ background: {MUTED}; }}
QScrollBar::handle:pressed {{ background: {SECONDARY}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
