import os
import unittest
from dataclasses import fields
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem

from gsheet_desktop.board import Server, Snapshot
from gsheet_desktop.ui import theme
from gsheet_desktop.ui.main_window import MainWindow
from gsheet_desktop.ui.tray import draw_icon


def luminance(color):
    # 화면에 쓰는 sRGB 값을 선형 광량으로 바꿔야 밝기의 차이를 비교할 수 있다.
    def linear(value):
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue, _ = QColor(color).getRgbF()
    return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)


def contrast(a, b):
    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


class ThemeTest(unittest.TestCase):
    def test_complete_themes_with_unique_ids(self):
        self.assertEqual([t.id for t in theme.THEMES], [
            "daylight", "deep-ocean", "dark-gold", "evergreen",
            "lavender-mist", "warm-paper", "monochrome",
        ])
        for choice in theme.THEMES:
            for field in fields(theme.Theme):
                if field.name not in ("id", "name", "dark"):
                    with self.subTest(theme=choice.id, role=field.name):
                        self.assertRegex(getattr(choice, field.name), r"^#[0-9A-F]{6}$")

    def test_disabled_controls_have_no_dashed_border(self):
        for c in theme.THEMES:
            with self.subTest(theme=c.id):
                self.assertNotRegex(theme._style(c), r":disabled[^{]*\{[^}]*\bdashed\b")

    def test_text_contrast(self):
        for c in theme.THEMES:
            for text, background in [
                (c.ink, c.paper), (c.ink, c.canvas), (c.secondary, c.paper),
                (c.primary, c.canvas), (c.primary_hover, c.canvas),
                (c.secondary, c.canvas), (c.paper, c.primary), (c.muted, c.header),
                (c.free, c.selected), (c.occupied, c.selected), (c.danger, c.rose),
            ]:
                with self.subTest(theme=c.id, text=text, background=background):
                    self.assertGreaterEqual(contrast(text, background), 4.5)


class ThemeSwitchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(theme.apply_theme, self.app, theme.current.id)
        theme.apply_theme(self.app, "daylight")

    def board(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.show_account_state("signed_in", "hong@example.com")
        window.show_snapshot(Snapshot((
            Server(2, "서버 A", "사용 가능", "-", "-", ""),
            Server(3, "서버 B", "사용 중", "홍길동", "2026-12-19 10:00:00", ""),
        ), "홍길동", datetime(2026, 12, 19, 11)))
        return window

    def test_switch_updates_existing_board_and_icons(self):
        window = self.board()
        table = window.server_table
        table.selectRow(0)
        status = table.item(0, 1)
        editor = window.my_cards()[0].reason_edit
        editor.setText("작성 중")
        buttons = (window.refresh_button, window.settings_button, window.logout_button)
        icons = [b.icon().pixmap(16, 16).toImage() for b in buttons]
        theme.apply_theme(self.app, "deep-ocean")
        window.refresh_theme()
        ocean = theme.get_theme("deep-ocean")
        self.assertIn(ocean.canvas, self.app.styleSheet())
        self.assertEqual(self.app.palette().color(QPalette.Window), QColor(ocean.canvas))
        self.assertEqual(self.app.palette().color(QPalette.Text), QColor(ocean.ink))
        self.assertIs(status, table.item(0, 1))
        self.assertTrue(status.isSelected())
        self.assertEqual(status.foreground().color(), QColor(ocean.free))
        self.assertEqual(table.item(1, 2).foreground().color(), QColor(ocean.primary_hover))
        self.assertEqual(editor.text(), "작성 중")
        for button, icon in zip(buttons, icons):
            self.assertNotEqual(icon, button.icon().pixmap(16, 16).toImage())

    def test_selected_status_uses_its_own_color(self):
        window = self.board()
        table = window.server_table
        for c in theme.THEMES:
            theme.apply_theme(self.app, c.id)
            window.refresh_theme()
            for row, expected in enumerate((c.free, c.occupied)):
                with self.subTest(theme=c.id, row=row):
                    table.selectRow(row)
                    option = QStyleOptionViewItem()
                    option.state |= QStyle.State_Selected
                    index = table.model().index(row, 1)
                    table.itemDelegate().initStyleOption(option, index)
                    self.assertEqual(option.palette.color(QPalette.HighlightedText), QColor(expected))

    def test_app_icon_pixels_stay_the_same(self):
        for pending in (False, True):
            original = draw_icon(32, pending).toImage()
            for c in theme.THEMES:
                theme.apply_theme(self.app, c.id)
                self.assertEqual(draw_icon(32, pending).toImage(), original)
