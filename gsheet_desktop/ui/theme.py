"""창의 배치와 무관하게 바꿀 수 있는 색을 역할별로 모은다."""

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QApplication, QStyle, QStyleFactory, QStyledItemDelegate, QStyleOptionViewItem,
    QTableWidgetItem, QWidget,
)

from gsheet_desktop.board import STATUS_FREE, STATUS_IN_USE


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    dark: bool
    canvas: str
    paper: str
    stripe: str
    ink: str
    secondary: str
    muted: str
    line: str
    edge: str
    header: str
    check_edge: str
    select_edge: str
    primary: str
    primary_hover: str
    primary_down: str
    tint: str
    selected: str
    focus: str
    free: str
    occupied: str
    warning_bg: str
    warning_edge: str
    danger: str
    rose: str
    rose_edge: str


# 첫 항목은 설정 항목이 없거나 읽을 수 없을 때의 기본값이다. 이 순서로 설정 창에도 표시한다.
THEMES = (
    Theme("daylight", "Daylight", dark=False,
          canvas="#F3F6FB", paper="#FFFFFF", stripe="#F8FAFE",
          ink="#192B46", secondary="#52657E", muted="#5E6C85",
          line="#D6DFEC", edge="#B2C2D9", header="#EAF0F8",
          check_edge="#8699B6", select_edge="#8FB3F1",
          primary="#245BD6", primary_hover="#194DBF", primary_down="#113D9D",
          tint="#ECF3FF", selected="#DBE9FF", focus="#0A306F",
          free="#007456", occupied="#92500E",
          warning_bg="#FFF6DE", warning_edge="#EAA742",
          danger="#AB3047", rose="#FFF6F6", rose_edge="#EAB9C1"),
    Theme("deep-ocean", "Deep Ocean", dark=True,
          canvas="#101B2B", paper="#19283D", stripe="#1D2F47",
          ink="#E5EDF9", secondary="#A6BAD4", muted="#97ACC7",
          line="#324661", edge="#516C89", header="#243852",
          check_edge="#86A2C3", select_edge="#5697CA",
          primary="#7CC7FF", primary_hover="#A1D6FF", primary_down="#62B2EB",
          tint="#1C3955", selected="#214666", focus="#CDEBFF",
          free="#62DFA9", occupied="#FFC27D",
          warning_bg="#3C3026", warning_edge="#B88049",
          danger="#FF9DA9", rose="#392534", rose_edge="#884658"),
    Theme("dark-gold", "Dark Gold", dark=True,
          canvas="#0C0C0D", paper="#18181A", stripe="#1D1D1F",
          ink="#F2F2F2", secondary="#BDBDC2", muted="#AAAAB2",
          line="#343436", edge="#5A5A5F", header="#29292C",
          check_edge="#929298", select_edge="#A99957",
          primary="#F5DC75", primary_hover="#FCE896", primary_down="#E7C451",
          tint="#302D21", selected="#423A1F", focus="#FFF1B4",
          free="#76E4A1", occupied="#FFA965",
          warning_bg="#3A2718", warning_edge="#975627",
          danger="#FF9299", rose="#3D1D23", rose_edge="#94404D"),
    Theme("evergreen", "Evergreen", dark=False,
          canvas="#EBF5F0", paper="#FBFEFC", stripe="#F2F9F5",
          ink="#142F2B", secondary="#425F59", muted="#506960",
          line="#C7DCD3", edge="#9ABBB2", header="#DDEEE6",
          check_edge="#679184", select_edge="#64AB98",
          primary="#00665B", primary_hover="#00564F", primary_down="#004239",
          tint="#D7F0E8", selected="#C4E8DC", focus="#093F38",
          free="#246317", occupied="#8A4707",
          warning_bg="#FFF2D8", warning_edge="#C98B33",
          danger="#A82942", rose="#FFF2F3", rose_edge="#DFA2AE"),
    Theme("lavender-mist", "Lavender Mist", dark=False,
          canvas="#F5F1FC", paper="#FFFEFF", stripe="#FAF8FE",
          ink="#261C3B", secondary="#625479", muted="#6C5C7D",
          line="#DFD5F1", edge="#C1AFD9", header="#EFE8FA",
          check_edge="#9780B6", select_edge="#B49BEA",
          primary="#713EC3", primary_hover="#6430B2", primary_down="#4F2396",
          tint="#EFE6FF", selected="#E5D8FD", focus="#371364",
          free="#006543", occupied="#89470B",
          warning_bg="#FFF2DB", warning_edge="#DC9130",
          danger="#AC214A", rose="#FFF2F6", rose_edge="#E6A8BC"),
    Theme("warm-paper", "Warm Paper", dark=False,
          canvas="#FAF2E4", paper="#FFFDF7", stripe="#FDF8EE",
          ink="#392919", secondary="#6F5740", muted="#765D41",
          line="#E5D5BA", edge="#CDB58D", header="#F4E8D1",
          check_edge="#A68756", select_edge="#D89845",
          primary="#99510B", primary_hover="#804006", primary_down="#653005",
          tint="#FFEDC8", selected="#FFE1A8", focus="#522A08",
          free="#14643B", occupied="#903D06",
          warning_bg="#FFECCA", warning_edge="#CA7B1B",
          danger="#A42035", rose="#FFEEE8", rose_edge="#E39B96"),
    Theme("monochrome", "Monochrome", dark=False,
          canvas="#EFF0F1", paper="#FFFFFF", stripe="#F7F8F9",
          ink="#171A1E", secondary="#474D56", muted="#565F69",
          line="#D3D7DA", edge="#A5ADB5", header="#E8EBEE",
          check_edge="#737E8A", select_edge="#858F9C",
          primary="#303842", primary_hover="#252D36", primary_down="#151C24",
          tint="#E8ECF0", selected="#DAE1E8", focus="#11151B",
          free="#006541", occupied="#904608",
          warning_bg="#FFF3DE", warning_edge="#D58D39",
          danger="#AD253B", rose="#FFF1F3", rose_edge="#E3AAB3"),
)
current = THEMES[0]


def get_theme(theme_id: str) -> Theme:
    return next((t for t in THEMES if t.id == theme_id), THEMES[0])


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
CONFIG_WIDTH, CONFIG_PATH_MAX_HEIGHT = 600, 132
SETTINGS_WIDTH, SETTINGS_GAP, FIELD_GAP = 460, 24, 17
SETTINGS_MARGINS = (32, 30, 32, 30)
SPIN_SIZE, DIALOG_SIZE = (134, 34), (84, 34)
UPDATE_WIDTH, UPDATE_MARGINS = 364, (24, 24, 24, 24)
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
    return {"primary": current.paper, "accent": current.primary_hover,
            "danger": current.danger}.get(variant, current.ink)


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
        color = current.ink
    elif column == 1:
        color = {STATUS_FREE: current.free, STATUS_IN_USE: current.occupied}.get(text)
    elif (column == 2 and text == "나") or (column == 5 and text.startswith("내가 ")):
        color = current.primary_hover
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


class BoardItemDelegate(QStyledItemDelegate):
    def initStyleOption(self, option: QStyleOptionViewItem, index) -> None:
        super().initStyleOption(option, index)
        # 선택 강조색이 서버 상태와 내 예약의 의미를 덮지 않게 칸마다 글자색을 유지한다.
        color = index.data(Qt.ForegroundRole)
        option.palette.setBrush(QPalette.HighlightedText, color or QColor(current.ink))


def apply_theme(app: QApplication, theme_id: str = "daylight") -> None:
    global current
    current = c = get_theme(theme_id)
    # 운영체제가 그리는 제목 줄에도 창 바탕의 밝기를 알려 준다.
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if c.dark else Qt.ColorScheme.Light)
    if not app.findChild(QStyle, "boardFusion"):
        fusion = QStyleFactory.create("Fusion")
        fusion.setParent(app)
        fusion.setObjectName("boardFusion")
    palette = QPalette()
    for role, color in (
        (QPalette.Window, c.canvas), (QPalette.WindowText, c.ink),
        (QPalette.Base, c.paper), (QPalette.AlternateBase, c.stripe), (QPalette.Text, c.ink),
        (QPalette.Button, c.paper), (QPalette.ButtonText, c.ink),
        (QPalette.Highlight, c.primary), (QPalette.HighlightedText, c.paper),
        (QPalette.PlaceholderText, c.muted), (QPalette.Accent, c.primary),
        (QPalette.Light, c.paper), (QPalette.Midlight, c.stripe), (QPalette.Mid, c.line),
        (QPalette.Dark, c.edge), (QPalette.Shadow, c.secondary),
    ):
        palette.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(c.muted))
    app.setPalette(palette)
    # Fusion은 Window 색으로 숫자 칸 외곽선을, Base 색으로 체크 표시 바탕을 만든다.
    palette.setColor(QPalette.Window, QColor(c.edge))
    palette.setColor(QPalette.Button, QColor(c.stripe))
    app.setPalette(palette, "QSpinBox")
    app.setPalette(palette, "QComboBox")
    palette.setColor(QPalette.Base, QColor(c.selected))
    app.setPalette(palette, "QCheckBox")
    app.setStyleSheet(_style(c))


# 포커스와 누름은 테두리 두께와 위아래 여백을 맞바꿔 버튼 크기를 유지한다.
def _style(c: Theme) -> str:
    return f"""
MainWindow, SettingsDialog, UpdateDialog, QScrollArea#boardArea, QWidget#boardBody {{
    background: {c.canvas}; border: none;
}}
QLabel, QCheckBox, QPushButton, QLineEdit, QSpinBox, QComboBox, QTableWidget, QListWidget {{
    font-size: {BODY}px; color: {c.ink};
}}
QLabel#heading {{ font-size: {TITLE}px; font-weight: bold; }}
QLabel#guide {{ font-size: {GUIDE}px; font-weight: bold; }}
QLabel#configHint {{ font-size: {TITLE}px; color: {c.secondary}; }}
QTextEdit#configPath {{
    font-size: {LOGIN_BUTTON}px; color: {c.ink}; background: {c.paper}; padding: 12px 16px;
    selection-background-color: {c.primary}; selection-color: {c.paper};
    border: 1px solid {c.edge}; border-radius: {PANEL_RADIUS}px;
}}
QLabel#account {{ font-size: {GREETING_TEXT}px; font-weight: bold; color: {c.ink}; }}
QLabel#secondary {{ color: {c.secondary}; }}
QLabel#newVersion {{ color: {c.primary}; }}
QLabel#processing {{ color: {c.primary_hover}; font-weight: bold; }}
QLabel#remaining {{ color: {c.occupied}; font-weight: bold; }}
QLabel#warning {{
    color: {c.danger}; background: {c.rose}; border: 1px solid {c.rose_edge};
    border-left: 4px solid {c.danger}; border-radius: {CONTROL_RADIUS}px; padding: 8px 12px;
}}
QScrollArea#cardArea {{
    background: {c.paper}; border: 1px solid {c.line}; border-radius: {PANEL_RADIUS}px;
}}
QWidget#cardStrip {{ background: transparent; }}
QLabel#emptyCards {{ color: {c.secondary}; font-size: {EMPTY_TEXT}px; }}
QFrame#serverCard {{
    background: {c.tint}; border: 1px solid {c.select_edge}; border-left: 4px solid {c.primary};
    border-radius: {PANEL_RADIUS}px;
}}
QFrame#serverCard QLabel#heading {{ color: {c.primary_hover}; font-size: {CARD_TITLE}px; }}
QLabel#reasonCaption {{ color: {c.secondary}; font-weight: bold; font-size: {SMALL}px; }}
QLabel#queue {{
    font-weight: bold; color: {c.secondary}; padding: 2px 8px;
    border: 1px solid transparent; border-radius: {PANEL_RADIUS}px;
}}
QLabel#queue[waiting="true"] {{
    color: {c.occupied}; background: {c.warning_bg}; border-color: {c.warning_edge};
}}
QLabel#settingsAccount {{
    font-weight: bold; color: {c.ink}; padding-bottom: 14px; border-bottom: 1px solid {c.line};
}}
QScrollArea#questions {{ border: 1px solid {c.edge}; background: {c.paper}; }}
QWidget#questionList {{ background: {c.paper}; }}
QFrame#separator {{ border: none; background: {c.line}; max-height: 1px; }}

QPushButton {{
    background: {c.paper}; border: 1px solid {c.edge}; border-radius: {CONTROL_RADIUS}px;
    font-weight: bold; padding: 5px 12px; outline: none;
}}
QPushButton:hover {{ background: {c.stripe}; border-color: {c.primary}; color: {c.primary_hover}; }}
QPushButton:pressed {{ background: {c.selected}; }}
QPushButton[variant="primary"] {{ background: {c.primary}; color: {c.paper}; border-color: {c.primary}; }}
QPushButton[variant="primary"]:hover {{ background: {c.primary_hover}; border-color: {c.primary_down}; }}
QPushButton[variant="primary"]:pressed {{ background: {c.primary_down}; }}
QPushButton[variant="accent"] {{ background: {c.tint}; color: {c.primary_hover}; border-color: {c.edge}; }}
QPushButton[variant="accent"]:hover {{ background: {c.selected}; border-color: {c.primary}; }}
QPushButton[variant="accent"]:pressed {{ background: {c.edge}; color: {c.focus}; }}
QPushButton[variant="danger"] {{ color: {c.danger}; background: {c.rose}; border-color: {c.rose_edge}; }}
QPushButton[variant="danger"]:hover {{ background: {c.paper}; border-color: {c.danger}; }}
QPushButton[variant="danger"]:pressed {{ background: {c.rose_edge}; color: {c.ink}; }}
QPushButton:enabled:hover {{ border-width: 2px; padding: 4px 11px; }}
QPushButton:enabled:focus {{ border: 3px solid {c.focus}; padding: 3px 10px; }}
QPushButton:enabled:pressed {{ border-width: 2px; padding: 5px 11px 3px; }}
QPushButton:disabled, QPushButton[variant]:disabled {{
    background: {c.header}; color: {c.muted}; border: 1px solid {c.line}; font-weight: normal;
}}
QPushButton#repoLink {{
    color: {c.primary}; background: transparent; border: none; padding: 4px 0;
    font-weight: normal;
}}
QPushButton#repoLink[download="true"] {{ text-decoration: underline; }}
QPushButton#repoLink:hover, QPushButton#repoLink:focus {{
    color: {c.primary_hover}; text-decoration: underline;
}}
LoginView QPushButton {{ font-size: {LOGIN_BUTTON}px; border-radius: {PANEL_RADIUS}px; }}

QLineEdit {{
    background: {c.paper}; border: 1px solid {c.edge}; border-radius: {CONTROL_RADIUS}px;
    padding: 5px 8px; selection-background-color: {c.primary}; selection-color: {c.paper};
}}
QLineEdit:hover {{ border-color: {c.primary}; }}
QLineEdit:focus {{ border: 2px solid {c.primary}; padding: 4px 7px; }}
QComboBox {{ padding-left: 6px; }}
QComboBox QAbstractItemView {{
    background: {c.paper}; color: {c.ink}; border: 1px solid {c.edge};
    font-size: {BODY}px; selection-background-color: {c.selected}; selection-color: {c.ink};
    outline: none;
}}
QComboBox QAbstractItemView::item {{ padding: 7px 8px; }}
QSpinBox {{ padding-left: 6px; selection-background-color: {c.primary}; selection-color: {c.paper}; }}
QSpinBox:disabled {{ color: {c.muted}; background: {c.header}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox:disabled {{ color: {c.muted}; }}
QCheckBox::indicator {{ width: 17px; height: 17px; }}
QCheckBox::indicator:unchecked {{
    width: 15px; height: 15px; background: {c.paper}; border: 1px solid {c.check_edge}; border-radius: 4px;
}}
QCheckBox::indicator:unchecked:enabled:hover {{ border-color: {c.primary}; background: {c.selected}; }}
QCheckBox::indicator:unchecked:disabled {{ border: 1px solid {c.line}; background: {c.header}; }}
QCheckBox:checked:enabled {{ color: {c.primary_hover}; font-weight: bold; }}
QCheckBox:hover {{ color: {c.primary}; }}
QCheckBox:pressed {{ color: {c.focus}; }}
QCheckBox:focus {{ color: {c.primary_down}; text-decoration: underline; }}

QTableWidget, QListWidget {{
    background: {c.paper}; alternate-background-color: {c.stripe}; border: 1px solid {c.line};
    border-radius: {PANEL_RADIUS}px; selection-background-color: {c.selected};
}}
QListWidget {{ selection-color: {c.ink}; }}
QTableWidget:focus, QListWidget:focus {{ border-color: {c.primary}; }}
QTableWidget {{ font-size: {CELL_TEXT}px; border-top-left-radius: 0; border-top-right-radius: 0; }}
/* Qt가 말줄임 폭을 계산할 때도 그릴 때와 같은 글꼴을 쓰게 한다. */
QHeaderView {{ background: {c.header}; font-weight: bold; font-size: {HEADER_TEXT}px; }}
QHeaderView::section {{
    background: {c.header}; color: {c.secondary};
    padding: 6px 0; border: none; border-bottom: 1px solid {c.line};
}}
QTableWidget::item {{ padding: 0 5px; border: none; border-bottom: 1px solid {c.header}; }}
QListWidget::item {{ color: {c.secondary}; padding: 3px 6px; border-bottom: 1px solid {c.header}; }}
QTableWidget::item:selected, QListWidget::item:selected {{
    background: {c.selected};
    border-top: 2px solid {c.select_edge}; border-bottom: 2px solid {c.select_edge};
}}
QTableWidget QPushButton {{ font-size: {ACTION_TEXT}px; padding: 6px; }}
QTableWidget QPushButton:hover {{ padding: 5px; }}
QTableWidget QPushButton:pressed {{ padding: 6px 5px 4px; }}

QScrollBar {{ background: {c.canvas}; border: none; }}
QScrollBar:vertical {{ width: 12px; }}
QScrollBar:horizontal {{ height: 12px; }}
QScrollBar::handle {{ background: {c.edge}; border-radius: 4px; margin: 2px; }}
QScrollBar::handle:vertical {{ min-height: 28px; }}
QScrollBar::handle:horizontal {{ min-width: 28px; }}
QScrollBar::handle:hover {{ background: {c.muted}; }}
QScrollBar::handle:pressed {{ background: {c.secondary}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
