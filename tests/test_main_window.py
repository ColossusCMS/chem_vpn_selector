import dataclasses
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

# 테스트 중에는 실제 화면에 창이 뜨지 않도록 Qt를 불러오기 전에 설정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QAbstractItemView, QApplication

from gsheet_desktop import __version__, app as desktop
from gsheet_desktop.alerts import Alert
from gsheet_desktop.board import Server, Snapshot, build_snapshot

from gsheet_desktop.ui.main_window import MainWindow, initial_size


NOW = datetime(2026, 12, 17, 14, 32, 10)
SNAP = Snapshot((
    Server(2, "DEV-01", "사용 가능", "-", "-", ""),
    Server(3, "DEV-02", "사용 중", "홍길동", "2026-12-17 09:10:00", "DB 이관 ~19시"),
    Server(4, "DEV-03", "사용 중", "김철수", "2026-12-17 13:05:00", ""),
    Server(5, "STG-01", "사용 중", "김철수", "어제부터", "배포 검증"),
), "김철수", NOW)

def rsv(rid, server, sender): return Alert("2026-12-17 14:00:00", "예약", server, sender, "-", "-", rid, "-")
QUEUE = (rsv("r0000001", "DEV-02", "박영희"), rsv("r0000002", "DEV-02", "김철수"),
         rsv("r0000003", "DEV-03", "박영희"), rsv("r0000004", "DEV-01", "김철수"))

def table_rows(window):
    t = window.server_table
    return [[t.item(r, c).text() for c in range(5)] for r in range(t.rowCount())]

class MainWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Qt 창을 만들려면 QApplication이 필요하고, 한 프로세스에 하나만 둘 수 있다.
        cls.app = QApplication.instance() or QApplication([])

    def test_recheck_missing_invalid_then_valid_config(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "config.json"
        self.enterContext(patch.dict(os.environ, {"GSHEET_DESKTOP_CONFIG": str(path)}))
        window = MainWindow(close_to_tray=True)
        self.addCleanup(window.hide)
        # 실제 창과 파일 읽기는 그대로 두고 앱 실행 환경과 구글 계정 연결만 대신한다.
        app = self.enterContext(patch.object(desktop, "QApplication")).return_value
        self.enterContext(patch.object(desktop, "SingleInstance"))
        self.enterContext(patch.object(desktop, "open_store"))
        self.enterContext(patch.object(desktop, "apply_theme"))
        self.enterContext(patch.object(desktop.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True))
        self.enterContext(patch.object(desktop.TrayIcon, "show"))
        notify = self.enterContext(patch.object(desktop.TrayIcon, "notify"))
        self.enterContext(patch.object(desktop, "MainWindow", return_value=window))
        connect = self.enterContext(patch.object(desktop, "_connect_account"))
        desktop.main()
        view = window.login_view
        self.assertIs(window._pages.currentWidget(), window.login_view)
        view.recheck_button.click()
        self.assertTrue(view.config_area.isVisible())
        self.assertEqual(view.config_path.toPlainText(), str(path.parent))
        self.assertTrue(view.login_button.isHidden())

        for content, reason in (("{", "config.json을 읽을 수 없습니다"),
                                ('{"spreadsheet_id":"sid"}', "config.json에 client_id 값이 없습니다")):
            path.write_text(content, encoding="utf-8")
            view.recheck_button.click()
            self.assertEqual(view.guide_label.text(), reason)
            self.assertEqual(view.config_path.toPlainText(), str(path))
            self.assertTrue(view.recheck_button.isVisible())
            self.assertTrue(view.login_button.isHidden())
        connect.assert_not_called()

        path.write_text('{"spreadsheet_id":"sid","client_id":"cid","client_secret":"sec"}', encoding="utf-8")
        view.recheck_button.click()
        self.assertTrue(view.login_button.isVisible())
        self.assertTrue(view.config_area.isHidden())
        connect.return_value.restore.assert_called_once_with()
        # 이후 로그인 재시도에서 설정을 다시 읽고 계정 연결을 중복 생성하면 안 된다.
        window.login_retry_requested.emit()
        connect.assert_called_once()

        # 파일을 넣고 로그인한 뒤에는 첫 숨김에서만 안내하고, 로그아웃 후에는 종료한다.
        window.show_account_state("signed_in", "kim@example.kr")
        for _ in range(2):
            window.show()
            window.close()
            self.assertFalse(window.isVisible())
        notify.assert_called_once()
        app.exit.assert_not_called()
        window.show_account_state("signed_out", None)
        window.show()
        window.close()
        app.exit.assert_called_once_with(0)

    def test_settings_button_emits(self):
        window = self.signed_in(); got = []
        window.settings_requested.connect(lambda: got.append(1))
        self.assertEqual(window.settings_button.text(), "설정")
        window.settings_button.click()
        self.assertEqual(got, [1])

    def test_header_buttons_keep_text_and_have_icons(self):
        window = self.signed_in()
        for button, text in ((window.refresh_button, "새로 고침"), (window.settings_button, "설정"),
                             (window.logout_button, "로그아웃")):
            with self.subTest(button=text):
                self.assertEqual(button.text(), text)
                self.assertFalse(button.icon().isNull())

    def test_title_on_login_and_board(self):
        window = MainWindow()
        window.show_account_state("signed_out", None)
        self.assertEqual(window.windowTitle(), f"VPN서버 접속 현황 v{__version__}")
        window.show_account_state("signed_in", "kim@example.kr")
        window.show_snapshot(SNAP)
        self.assertEqual(window.windowTitle(), f"VPN서버 접속 현황 v{__version__}")

    @patch("gsheet_desktop.__version__", "2.3.4")
    def test_title_uses_package_version(self):
        self.assertEqual(MainWindow().windowTitle(), "VPN서버 접속 현황 v2.3.4")

    def test_initial_size(self):
        window = MainWindow()
        self.assertEqual(window.size(), initial_size(window.screen().availableGeometry().size()))

    def test_initial_size_caps_each_dimension_in_logical_pixels(self):
        for available, expected in (
            ((2560, 1392), (1100, 1066)),
            ((1920, 1040), (1100, 936)),
            ((1366, 728), (1100, 655)),
            ((1092, 582), (982, 523)),
            ((910, 485), (819, 436)),
            ((1000, 1200), (900, 1066)),
        ):
            with self.subTest(available=available):
                self.assertEqual(initial_size(QSize(*available)), QSize(*expected))

    def assert_close_requests(self, window, *, quit_app):
        quit_requested, hidden = Mock(), Mock()
        window.quit_requested.connect(quit_requested)
        window.hidden_to_tray.connect(hidden)
        window.show()
        window.close()
        if quit_app:
            quit_requested.assert_called_once_with()
            hidden.assert_not_called()
        else:
            quit_requested.assert_not_called()
            hidden.assert_called_once_with()
            self.assertFalse(window.isVisible())
        window.hide()

    def test_close_missing_or_invalid_config_quits(self):
        for error in ("", "config.json을 읽을 수 없습니다"):
            with self.subTest(error=error):
                window = MainWindow(close_to_tray=True)
                window.show_config_needed(Path("/Tools/config.json"), error)
                self.assert_close_requests(window, quit_app=True)

    def test_close_by_account_state(self):
        for state, quit_app in (("signed_out", True), ("signing_in", True), ("signed_in", False),
                                ("restoring", False), ("offline", False)):
            with self.subTest(state=state):
                window = MainWindow(close_to_tray=True)
                window.show_account_state(state, "kim@example.kr" if state == "signed_in" else None)
                self.assert_close_requests(window, quit_app=quit_app)

    def test_close_after_sign_out_quits(self):
        window = MainWindow(close_to_tray=True)
        window.show_account_state("signed_in", "kim@example.kr")
        window.show_account_state("signed_out", None)
        self.assert_close_requests(window, quit_app=True)

    def test_close_without_tray_does_not_signal(self):
        for state in ("signed_out", "signed_in"):
            with self.subTest(state=state):
                window = MainWindow()
                window.show_account_state(state, None)
                requested = Mock()
                window.hidden_to_tray.connect(requested)
                window.quit_requested.connect(requested)
                window.show()
                self.assertTrue(window.close())
                self.assertFalse(window.isVisible())
                requested.assert_not_called()

    def test_history_newest_first(self):
        window = MainWindow()
        window.add_history("14:12", "첫 번째")
        window.add_history("14:30", "두 번째")
        self.assertEqual(window.history_list.item(0).text(), "14:30  두 번째")
        self.assertEqual(window.history_list.item(1).text(), "14:12  첫 번째")

    def test_history_keeps_latest_100(self):
        window = MainWindow()
        for i in range(101):
            window.add_history("00:00", f"알림 {i}")
        self.assertEqual(window.history_list.count(), 100)
        self.assertEqual(window.history_list.item(0).text(), "00:00  알림 100")
        self.assertEqual(window.history_list.item(99).text(), "00:00  알림 1")

    def test_show_and_raise_restores_minimized(self):
        window = MainWindow()
        window.showMinimized()
        window.show_and_raise()
        self.assertTrue(window.isVisible())
        self.assertFalse(window.isMinimized())

    def test_starts_on_login_view(self):
        window = MainWindow()
        self.assertIs(window.centralWidget().currentWidget(), window.login_view)

    def test_signed_in_shows_content_with_email(self):
        window = MainWindow()
        window.show_account_state("signed_in", "hong@example.kr")
        self.assertIsNot(window.centralWidget().currentWidget(), window.login_view)
        self.assertEqual(window.account_label.text(), "hong@example.kr님, 안녕하세요!")

    def test_back_to_login_view_on_sign_out(self):
        window = MainWindow()
        window.show_account_state("signed_in", "hong@example.kr")
        window.show_account_state("signed_out", None)
        self.assertIs(window.centralWidget().currentWidget(), window.login_view)

    def test_login_signals_are_relayed(self):
        window = MainWindow(); got = []
        window.login_requested.connect(lambda: got.append("login"))
        window.login_cancel_requested.connect(lambda: got.append("cancel"))
        window.login_retry_requested.connect(lambda: got.append("retry"))
        window.logout_requested.connect(lambda: got.append("logout"))
        window.login_view.login_button.click(); window.login_view.cancel_button.click()
        window.login_view.retry_button.click(); window.logout_button.click()
        self.assertEqual(got, ["login", "cancel", "retry", "logout"])

    def test_login_message_goes_to_login_view(self):
        window = MainWindow()
        window.show_login_message("config.json에 client_id 값이 없습니다")
        self.assertEqual(window.login_view.message_label.text(), "config.json에 client_id 값이 없습니다")

    def test_login_url_goes_to_login_view(self):
        window = MainWindow()
        window.login_view.set_state("signing_in")
        window.show_login_url("https://accounts.google.com/o/oauth2/v2/auth?x=1")
        self.assertFalse(window.login_view.copy_button.isHidden())

    def signed_in(self):
        window = MainWindow(clock=lambda: NOW)
        window.show_account_state("signed_in", "kim@example.kr")
        return window

    def test_before_first_snapshot(self):
        window = self.signed_in()
        self.assertEqual(window.account_label.text(), "kim@example.kr님, 안녕하세요!")
        self.assertEqual(window.last_fetch_label.text(), "조회 중…")
        self.assertEqual(window.server_table.rowCount(), 0)

    def test_table_shows_servers(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        headers = [window.server_table.horizontalHeaderItem(c).text() for c in range(7)]
        self.assertEqual(headers, ["서버", "상태", "사용자", "시작 시각",
                                   "장기접속 사유(~종료예정일시)", "예약", "동작"])
        self.assertEqual(window.server_table.horizontalHeaderItem(4).toolTip(), headers[4])
        self.assertEqual(table_rows(window), [
            ["DEV-01", "사용 가능", "-", "-", ""],
            ["DEV-02", "사용 중", "홍길동", "2026-12-17 09:10:00", "DB 이관 ~19시"],
            ["DEV-03", "사용 중", "나", "2026-12-17 13:05:00", ""],
            ["STG-01", "사용 중", "나", "어제부터", "배포 검증"]])

    def test_all_column_headers_are_centered(self):
        window = self.signed_in()
        table = window.server_table
        header = table.horizontalHeader()
        for column in range(7):
            override = table.horizontalHeaderItem(column).data(Qt.TextAlignmentRole)
            self.assertEqual(override or header.defaultAlignment(), Qt.AlignCenter, column)

    def test_board_cell_alignment(self):
        window = self.signed_in()
        window.show_snapshot(dataclasses.replace(SNAP, alerts=QUEUE))
        table = window.server_table
        left = Qt.AlignLeft | Qt.AlignVCenter
        expected = (left, Qt.AlignCenter, Qt.AlignCenter, Qt.AlignCenter, left, Qt.AlignCenter)
        for row in range(table.rowCount()):
            for column, alignment in enumerate(expected):
                self.assertEqual(table.item(row, column).textAlignment(), alignment, (row, column))
        # 같은 칸이 다음 조회에서 '-'로 바뀌면 정렬도 함께 바뀐다.
        server = dataclasses.replace(SNAP.servers[0], reason="-")
        window.show_snapshot(dataclasses.replace(SNAP, servers=(server,)))
        self.assertEqual(table.item(0, 4).textAlignment(), Qt.AlignCenter)

    def test_server_names_fit_on_first_show_at_default_width(self):
        window = self.signed_in()
        self.addCleanup(window.close)
        window.resize(1100, 700)
        names = ("STG-BATCH-APP-01", "통합테스트관리서버실", "WWWW-WWWW-WWWW-1")
        servers = tuple(dataclasses.replace(s, name=n) for s, n in zip(SNAP.servers, names))
        window.show_snapshot(dataclasses.replace(SNAP, servers=servers))
        window.show()
        self.app.processEvents()
        table = window.server_table
        for row, name in enumerate(names):
            hint = table.sizeHintForIndex(table.model().index(row, 0))
            self.assertGreaterEqual(table.columnWidth(0), hint.width(), name)

    def test_header_after_snapshot(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        self.assertEqual(window.account_label.text(), "김철수(kim@example.kr)님, 안녕하세요!")
        self.assertEqual(window.last_fetch_label.text(), "마지막 조회 14:32:10")

    def test_greeting_only_uses_a_name_from_the_roster(self):
        window = self.signed_in()
        email = "kim@example.kr"
        snap = build_snapshot([], [], email, NOW)
        self.assertEqual(snap.my_name, "kim")  # 시트에서 사용하는 이름은 유지한다.
        window.show_snapshot(snap)
        self.assertEqual(window.account_label.text(), "kim@example.kr님, 안녕하세요!")
        window.show_snapshot(build_snapshot([], [[email, "kim"]], email, NOW))
        self.assertEqual(window.account_label.text(), "kim(kim@example.kr)님, 안녕하세요!")

    def test_long_greeting_elides_and_restores_on_resize(self):
        window = MainWindow()
        email = "a.very.long.account.for.testing@example.invalid"
        window.show_account_state("signed_in", email)
        window.show_snapshot(SNAP)
        window.resize(800, 600)
        window.show()
        self.addCleanup(window.close)
        self.app.processEvents()
        label = window.account_label
        full = f"김철수({email})님, 안녕하세요!"
        self.assertEqual(label.toolTip(), full)
        self.assertTrue(label.text().endswith("…"))
        window.resize(1400, 600)
        self.app.processEvents()
        self.assertEqual(label.text(), full)
        window.show_account_state("signed_out", None)
        self.assertEqual((label.text(), label.toolTip()), ("", ""))

    def test_my_cards(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        self.assertEqual(window.my_card_texts(), [
            ["DEV-03", "13:05부터 · 1시간 27분째", ""],
            ["STG-01", "시작: 어제부터", "배포 검증"]])
        self.assertTrue(window.my_empty_label.isHidden())

    def test_no_my_servers(self):
        window = self.signed_in()
        window.show_snapshot(Snapshot(SNAP.servers, "박영희", NOW))
        self.assertEqual(window.my_card_texts(), [])
        self.assertFalse(window.my_empty_label.isHidden())
        self.assertEqual(window.my_empty_label.text(), "사용 중인 서버가 없습니다")

    def test_card_count_does_not_move_table(self):
        window = self.signed_in()
        window.resize(820, 720)  # 세 장이면 가로 막대가 나타나는 폭이다.
        window.show()
        self.addCleanup(window.close)
        positions = []
        for count in (0, 1, 3, 0):
            rows = tuple(dataclasses.replace(SNAP.servers[2], name=f"DEV-{i}") for i in range(count))
            window.show_snapshot(Snapshot(rows, SNAP.my_name, NOW))
            # 카드 배치 뒤에 생기는 스크롤 영역의 크기 변경까지 처리한다.
            self.app.processEvents()
            self.app.processEvents()
            area, table = window._card_area, window.server_table
            self.assertTrue(area.isVisible())
            self.assertEqual(window.my_empty_label.isVisible(), count == 0)
            self.assertEqual(area.horizontalScrollBar().maximum() > 0, count == 3)
            positions.append((area.height(), table.mapTo(window, table.rect().topLeft()).y()))
        self.assertEqual(len(set(positions)), 1)

    def test_table_stops_at_eight_rows_and_history_gets_extra_height(self):
        window = self.signed_in()
        window.resize(1100, 1000)
        window.show()
        self.addCleanup(window.close)
        rows = tuple(dataclasses.replace(SNAP.servers[0], name=f"DEV-{i}") for i in range(10))
        table = window.server_table
        for count in (8, 10):
            window.show_snapshot(Snapshot(rows[:count], SNAP.my_name, NOW))
            self.app.processEvents()
            self.assertEqual(table.viewport().height(), 8 * table.rowHeight(0))
            self.assertEqual(table.verticalScrollBar().maximum(), count - 8)
        height, history = table.height(), window.history_list.height()
        window.resize(1100, 1150)
        self.app.processEvents()
        self.assertEqual(table.height(), height)
        self.assertEqual(window.history_list.height(), history + 150)

    def test_narrow_window_keeps_actions_in_view(self):
        window = self.signed_in()
        window.show_snapshot(dataclasses.replace(SNAP, alerts=QUEUE))
        window.resize(initial_size(QSize(910, 485)))
        window.show()
        self.addCleanup(window.close)
        self.app.processEvents()
        table = window.server_table
        self.assertEqual(table.horizontalScrollBar().maximum(), 0)
        self.assertGreaterEqual(table.viewport().height(), table.rowHeight(0))
        self.assertTrue(window.reserve_button(1).isVisible())
        window.show_connection_error("구글에 연결할 수 없습니다. 네트워크를 확인해 주세요.")
        self.app.processEvents()
        self.assertEqual(window.size(), initial_size(QSize(910, 485)))

    def test_connection_error_keeps_board_and_clears_on_success(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        window.show_connection_error("구글에 연결할 수 없습니다. 네트워크를 확인해 주세요.")
        self.assertFalse(window.connection_label.isHidden())
        self.assertEqual(window.connection_label.text(), "연결 끊김: 구글에 연결할 수 없습니다. 네트워크를 확인해 주세요.")
        self.assertEqual(window.server_table.rowCount(), 4)
        window.show_snapshot(SNAP)
        self.assertTrue(window.connection_label.isHidden())

    def test_clear_board(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        window.show_connection_error("x"); window.clear_board()
        self.assertEqual((window.server_table.rowCount(), window.my_card_texts()), (0, []))
        self.assertTrue(window.connection_label.isHidden())
        self.assertEqual(window.last_fetch_label.text(), "조회 중…")

    def test_selection_survives_redraw(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        window.server_table.selectRow(2)
        reordered = Snapshot((SNAP.servers[2],) + SNAP.servers[:2] + SNAP.servers[3:], "김철수", NOW)
        window.show_snapshot(reordered)
        self.assertEqual(window.server_table.currentRow(), 0)       # DEV-03을 따라간다

    def test_table_is_read_only(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        self.assertEqual(window.server_table.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)

    def test_refresh_button_emits(self):
        window = self.signed_in(); got = []
        window.refresh_requested.connect(lambda: got.append(1))
        window.refresh_button.click()
        self.assertEqual(got, [1])

    def test_elapsed_updates_without_new_snapshot(self):
        times = [NOW]
        window = MainWindow(clock=lambda: times[0])
        window.show_account_state("signed_in", "kim@example.kr"); window.show_snapshot(SNAP)
        times[0] = datetime(2026, 12, 17, 15, 5, 0)
        window.refresh_elapsed()       # 30초 타이머가 부르는 메서드
        self.assertEqual(window.my_card_texts()[0][1], "13:05부터 · 2시간 0분째")
        times[0] = datetime(2026, 12, 18, 0, 5)
        window.refresh_elapsed()
        self.assertEqual(window.my_card_texts()[0][1], "12-17 13:05부터 · 11시간 0분째")

    def test_long_card_name_and_changing_queue(self):
        # 테마가 없는 기본 글꼴에서도 대기 인원과 관계없이 말줄임되는 길이로 둔다.
        name = "긴이름서버" * 8
        row = dataclasses.replace(SNAP.servers[2], name=name)
        queue = tuple(rsv(str(i), name, f"대기자{i}") for i in range(12))
        window = self.signed_in()
        window.show()
        self.addCleanup(window.close)
        for alerts, text in ((queue, "대기 12명"), ((), "대기 없음")):
            window.show_snapshot(Snapshot((row,), SNAP.my_name, NOW, alerts))
            self.app.processEvents()
            card = window.my_cards()[0]
            self.assertEqual(card.name_label.toolTip(), name)
            self.assertTrue(card.name_label.text().endswith("…"))
            self.assertLess(card.name_label.geometry().right(), card.queue_label.x())
            self.assertEqual(card.queue_label.text(), text)
            self.assertLess(card.save_button.geometry().bottom(), card.finish_button.y())

    def test_table_buttons_do_not_take_focus(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        policies = {window.action_button(r).focusPolicy() for r in range(4)}
        self.assertEqual(policies, {Qt.FocusPolicy.NoFocus})

    def test_clicking_button_selects_its_row_and_keeps_it(self):
        window = self.signed_in(); window.show_snapshot(SNAP); window.show()
        window.server_table.selectRow(3)
        window.action_button(1).click()
        self.assertEqual(window.server_table.currentRow(), 1)
        window.set_busy(True); QApplication.processEvents()
        window.show_snapshot(Snapshot(SNAP.servers, "김철수", NOW))
        window.set_busy(False); QApplication.processEvents()
        self.assertEqual(window.server_table.currentRow(), 1)
        self.assertEqual([i.row() for i in window.server_table.selectionModel().selectedRows()], [1])

    def test_reservation_column(self):
        window = self.signed_in(); window.show_snapshot(dataclasses.replace(SNAP, alerts=QUEUE))
        self.assertEqual(window.server_table.horizontalHeaderItem(5).text(), "예약")
        self.assertEqual([window.server_table.item(r, 5).text() for r in range(4)], ["내가 1번", "내가 2번", "1명", "-"])

    def test_reserve_buttons_by_state(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        texts = lambda: [b.text() if (b := window.reserve_button(r)) else None for r in range(4)]
        self.assertEqual(texts(), [None, "예약", None, None])
        window.show_snapshot(dataclasses.replace(SNAP, alerts=QUEUE))
        self.assertEqual(texts(), ["예약 취소", "예약 취소", None, None])
        self.assertEqual(window.action_button(0).text(), "사용 시작")                 # 첫째 버튼은 그대로
        self.assertEqual(window.reserve_button(1).focusPolicy(), Qt.FocusPolicy.NoFocus)

    def test_reserve_buttons_emit_and_follow_busy(self):
        window = self.signed_in(); window.show_snapshot(SNAP); made, cancelled = [], []
        window.reserve_requested.connect(made.append); window.reserve_cancel_requested.connect(cancelled.append)
        window.reserve_button(1).click()
        window.show_snapshot(dataclasses.replace(SNAP, alerts=QUEUE))
        window.reserve_button(0).click()
        self.assertEqual((made, cancelled), (["DEV-02"], ["DEV-01"]))
        self.assertEqual(window.server_table.currentRow(), 0)
        window.set_busy(True)
        self.assertFalse(window.reserve_button(1).isEnabled())

    def test_card_shows_waiting_count(self):
        window = self.signed_in(); window.show_snapshot(dataclasses.replace(SNAP, alerts=QUEUE))
        self.assertEqual([c.queue_label.text() for c in window.my_cards()], ["대기 1명", "대기 없음"])

    def test_action_buttons_by_state(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        texts = [b.text() if (b := window.action_button(r)) else None for r in range(4)]
        self.assertEqual(texts, ["사용 시작", "확인 요청", "사용 완료", "사용 완료"])

    def test_table_buttons_emit_server_name(self):
        window = self.signed_in(); window.show_snapshot(SNAP); started, finished = [], []
        window.start_requested.connect(started.append); window.finish_requested.connect(finished.append)
        window.action_button(0).click(); window.action_button(2).click()
        self.assertEqual((started, finished), (["DEV-01"], ["DEV-03"]))

    def test_buttons_follow_new_snapshot(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        taken = Server(2, "DEV-01", "사용 중", "홍길동", "2026-12-17 14:30:00", "")
        window.show_snapshot(Snapshot((taken,) + SNAP.servers[1:], "김철수", NOW))
        self.assertEqual(window.action_button(0).text(), "확인 요청")

    def test_card_finish_emits(self):
        window = self.signed_in(); window.show_snapshot(SNAP); finished = []
        window.finish_requested.connect(finished.append)
        window.my_cards()[1].finish_button.click()
        self.assertEqual(finished, ["STG-01"])

    def test_reason_save(self):
        window = self.signed_in(); window.show_snapshot(SNAP); saved = []
        window.reason_requested.connect(lambda name, reason: saved.append((name, reason)))
        card = window.my_cards()[0]
        self.assertFalse(card.save_button.isEnabled())
        card.reason_edit.setText("  DB 점검 ~18시 ")
        self.assertTrue(card.save_button.isEnabled())
        card.save_button.click()
        self.assertEqual(saved, [("DEV-03", "DB 점검 ~18시")])
        self.assertEqual(card.reason_edit.maxLength(), 200)

    def test_typed_reason_survives_redraw(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        first, second = window.my_cards()
        first.reason_edit.setText("입력 중")
        changed = Snapshot(SNAP.servers[:3] + (dataclasses.replace(SNAP.servers[3], reason="새 이유"),), "김철수", NOW)
        window.show_snapshot(changed)
        self.assertIs(window.my_cards()[0], first)                       # 카드를 다시 만들지 않았다
        self.assertEqual(first.reason_edit.text(), "입력 중")
        self.assertEqual(second.reason_edit.text(), "새 이유")            # 고치지 않은 칸은 시트를 따라간다
        saved = Snapshot(SNAP.servers[:2] + (dataclasses.replace(SNAP.servers[2], reason="입력 중"),) + changed.servers[3:], "김철수", NOW)
        window.show_snapshot(saved)
        self.assertFalse(first.save_button.isEnabled())                   # 시트와 같아졌다

    def test_set_busy_blocks_actions(self):
        window = self.signed_in(); window.show_snapshot(SNAP); window.set_busy(True)
        card = window.my_cards()[0]; card.reason_edit.setText("고침")
        self.assertFalse(window.action_button(0).isEnabled())
        self.assertFalse(card.finish_button.isEnabled())
        self.assertFalse(card.save_button.isEnabled())
        window.show_snapshot(Snapshot(SNAP.servers, "김철수", NOW))
        self.assertFalse(window.action_button(2).isEnabled())             # 새로 그려도 막혀 있다
        window.set_busy(False)
        self.assertTrue(window.action_button(0).isEnabled())
        self.assertTrue(card.save_button.isEnabled())


    def visible_board(self):
        window = self.signed_in()
        self.addCleanup(window.close)
        window.show_snapshot(SNAP)
        window.show()
        self.app.processEvents()
        return window

    def test_only_accepted_button_spins_until_done(self):
        window = self.visible_board()
        self.assertFalse(window._spin_timer.isActive())
        card = window.my_cards()[0]
        card.reason_edit.setText("변경")
        for signal in (window.start_requested, window.finish_requested, window.reason_requested,
                       window.check_requested, window.reserve_requested, window.reserve_cancel_requested):
            signal.connect(lambda *args: window.set_busy(True))
        for button in (window.action_button(0), window.action_button(1), window.action_button(2),
                       window.reserve_button(1), card.finish_button, card.save_button):
            with self.subTest(text=button.text()):
                before = (button.text(), button.geometry(), window.last_fetch_label.geometry())
                button.click()
                self.app.processEvents()
                self.assertEqual((button.text(), button.geometry(), window.last_fetch_label.geometry()), before)
                self.assertTrue(window.processing_label.isVisible())
                self.assertFalse(button.isEnabled())
                self.assertTrue(window._spin_timer.isActive())
                angle = button.angle
                self.assertIsNotNone(angle)
                window._advance_spin()
                self.assertNotEqual(angle, button.angle)
                # 버튼이 잠긴 사이 다른 요청을 시도해도 표시는 옮겨 가지 않는다.
                window.action_button(3).click()
                self.assertIsNone(window.action_button(3).angle)
                self.assertIsNotNone(button.angle)
                window.set_busy(False)
                self.assertIsNone(button.angle)
                self.assertFalse(window.processing_label.isVisible())
                self.assertFalse(window._spin_timer.isActive())
        window.show_snapshot(dataclasses.replace(SNAP, alerts=QUEUE))
        cancel = window.reserve_button(1)
        cancel.click()
        self.assertIsNotNone(cancel.angle)
        window.set_busy(False)
        self.assertIsNone(cancel.angle)

    def test_working_button_tracks_server_and_action_after_redraw(self):
        window = self.visible_board()
        window.reserve_requested.connect(lambda name: window.set_busy(True))
        window.reserve_button(1).click()
        reordered = dataclasses.replace(SNAP, servers=SNAP.servers[1:] + SNAP.servers[:1])
        window.show_snapshot(reordered)
        self.assertIsNotNone(window.reserve_button(0).angle)
        self.assertIsNone(window.action_button(0).angle)
        window.show_snapshot(dataclasses.replace(reordered, alerts=QUEUE))
        self.assertIsNone(window.reserve_button(0).angle)  # 이제 예약 취소 버튼이다.
        self.assertTrue(window.processing_label.isVisible())
        window.set_busy(False)

    def test_duplicate_names_do_not_duplicate_indicator_on_redraw(self):
        window = self.visible_board()
        snap = dataclasses.replace(SNAP, servers=(SNAP.servers[0], SNAP.servers[0]))
        window.show_snapshot(snap)
        window.start_requested.connect(lambda name: window.set_busy(True))
        window.action_button(1).click()
        window.show_snapshot(snap)
        self.assertIsNone(window.action_button(0).angle)
        self.assertIsNotNone(window.action_button(1).angle)
        window.set_busy(False)
        self.assertIsNone(window.action_button(1).angle)

    def test_card_and_table_finish_indicators_stay_separate(self):
        window = self.visible_board()
        window.finish_requested.connect(lambda name: window.set_busy(True))
        card = window.my_cards()[0]
        for button, other in ((card.finish_button, window.action_button(2)),
                              (window.action_button(2), card.finish_button)):
            button.click()
            window.show_snapshot(SNAP)
            self.assertIsNotNone(button.angle)
            self.assertIsNone(other.angle)
            # 대기 중인 자동 기록은 윗줄에서만 표시한다.
            window.finish_action_indicator()
            self.assertTrue(window.processing_label.isVisible())
            self.assertIsNone(button.angle)
            self.assertFalse(button.isEnabled())
            window.set_busy(False)

    def test_rejected_request_does_not_mark_later_automatic_job(self):
        window = self.visible_board()
        window.action_button(0).click()  # 요청을 받아 줄 작업이 없다.
        self.assertFalse(window._spin_timer.isActive())
        window.set_busy(True)
        self.assertTrue(window.processing_label.isVisible())
        self.assertIsNone(window.action_button(0).angle)
        window.hide()
        self.assertFalse(window._spin_timer.isActive())
        window.show()
        self.assertTrue(window._spin_timer.isActive())
        window.set_busy(False)
        self.assertFalse(window._spin_timer.isActive())

    def test_only_manual_refresh_spins_until_next_result(self):
        window = self.visible_board()
        window.show_snapshot(SNAP)
        self.assertFalse(window._spin_timer.isActive())
        for complete in (lambda: window.show_snapshot(SNAP), lambda: window.show_connection_error("실패")):
            window.refresh_button.click()
            self.assertTrue(window._spin_timer.isActive())
            self.assertFalse(window.processing_label.isVisible())
            self.assertIsNotNone(window.refresh_button.angle)
            complete()
            self.assertIsNone(window.refresh_button.angle)
            self.assertFalse(window._spin_timer.isActive())
        window.refresh_button.click()
        window._refresh_until = -1
        window._advance_spin()
        self.assertFalse(window._spin_timer.isActive())

    def test_refresh_result_does_not_stop_active_write(self):
        window = self.visible_board()
        window.start_requested.connect(lambda name: window.set_busy(True))
        window.action_button(0).click()
        window.refresh_button.click()
        window.show_snapshot(SNAP)
        self.assertIsNone(window.refresh_button.angle)
        self.assertIsNotNone(window.action_button(0).angle)
        self.assertTrue(window._spin_timer.isActive())
        window.set_busy(False)

    def test_indicators_clear_on_error_logout_and_clear_board(self):
        window = self.visible_board()
        window.start_requested.connect(lambda name: window.set_busy(True))
        for reset in (lambda: window.show_connection_error("오류"),
                      lambda: window.show_account_state("signed_out", None), window.clear_board):
            window.show_account_state("signed_in", "kim@example.kr")
            window.show_snapshot(SNAP)
            window.action_button(0).click()
            window.refresh_button.click()
            reset()
            self.assertTrue(window.processing_label.isHidden())
            self.assertIsNone(window.refresh_button.angle)
            self.assertFalse(window._spin_timer.isActive())
            if window.server_table.rowCount():
                self.assertIsNone(window.action_button(0).angle)
                self.assertFalse(window.action_button(0).isEnabled())
            window.set_busy(False)

    def test_check_button_emits(self):
        window = self.signed_in(); window.show_snapshot(SNAP); got = []
        window.check_requested.connect(got.append)
        window.action_button(1).click()
        self.assertEqual(got, ["DEV-02"])

    def test_check_button_waits_for_reply(self):
        window = self.signed_in()
        mine = Alert("2026-12-17 14:30:00", "확인요청", "DEV-02", "김철수", "홍길동", "-", "aaaa1111", "-")
        window.show_snapshot(dataclasses.replace(SNAP, alerts=(mine,)))
        self.assertEqual((window.action_button(1).text(), window.action_button(1).isEnabled()), ("응답 대기 중", False))
        answered = Alert("2026-12-17 14:31:00", "확인응답", "DEV-02", "홍길동", "김철수", "계속 사용 중", "cccc3333", "aaaa1111")
        window.show_snapshot(dataclasses.replace(SNAP, alerts=(mine, answered)))
        self.assertEqual((window.action_button(1).text(), window.action_button(1).isEnabled()), ("확인 요청", True))

    def test_no_check_button_without_user(self):
        window = self.signed_in()
        odd = (Server(2, "A", "사용 중", "-", "-", ""), Server(3, "B", "사용 중", "", "", ""), Server(4, "C", "점검 중", "홍길동", "", ""))
        window.show_snapshot(Snapshot(odd, "김철수", NOW))
        self.assertEqual([window.action_button(r) for r in range(3)], [None, None, None])


if __name__ == "__main__":
    unittest.main()
