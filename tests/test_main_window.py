import dataclasses
import os
import unittest
from datetime import datetime

# 테스트 중에는 실제 화면에 창이 뜨지 않도록 Qt를 불러오기 전에 설정한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QApplication

from gsheet_desktop.alerts import Alert
from gsheet_desktop.board import Server, Snapshot

from gsheet_desktop.ui.main_window import MainWindow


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

    def test_settings_button_emits(self):
        window = self.signed_in(); got = []
        window.settings_requested.connect(lambda: got.append(1))
        self.assertEqual(window.settings_button.text(), "설정")
        window.settings_button.click()
        self.assertEqual(got, [1])

    def test_title(self):
        self.assertEqual(MainWindow().windowTitle(), "서버 현황")

    def test_initial_size(self):
        window = MainWindow()
        self.assertEqual((window.width(), window.height()), (900, 600))

    def test_close_hides_to_tray(self):
        window = MainWindow(close_to_tray=True)
        hidden = []
        window.hidden_to_tray.connect(lambda: hidden.append(1))
        window.show()
        window.close()
        self.assertFalse(window.isVisible())
        self.assertEqual(len(hidden), 1)

    def test_close_without_tray_does_not_signal(self):
        window = MainWindow()
        hidden = []
        window.hidden_to_tray.connect(lambda: hidden.append(1))
        window.show()
        window.close()
        self.assertEqual(hidden, [])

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
        self.assertEqual(window.account_label.text(), "로그인됨: hong@example.kr")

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
        self.assertEqual(window.account_label.text(), "로그인됨: kim@example.kr")
        self.assertEqual(window.last_fetch_label.text(), "조회 중…")
        self.assertEqual(window.server_table.rowCount(), 0)

    def test_table_shows_servers(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        headers = [window.server_table.horizontalHeaderItem(c).text() for c in range(7)]
        self.assertEqual(headers, ["서버", "상태", "사용자", "시작 시각", "이유", "예약", "동작"])
        self.assertEqual(table_rows(window), [
            ["DEV-01", "사용 가능", "-", "-", ""],
            ["DEV-02", "사용 중", "홍길동", "2026-12-17 09:10:00", "DB 이관 ~19시"],
            ["DEV-03", "사용 중", "나", "2026-12-17 13:05:00", ""],
            ["STG-01", "사용 중", "나", "어제부터", "배포 검증"]])

    def test_header_after_snapshot(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        self.assertEqual(window.account_label.text(), "로그인됨: 김철수 (kim@example.kr)")
        self.assertEqual(window.last_fetch_label.text(), "마지막 조회 14:32:10")

    def test_my_cards(self):
        window = self.signed_in(); window.show_snapshot(SNAP)
        self.assertEqual(window.my_card_texts(), [
            ["DEV-03", "13:05부터 1시간 27분째", ""],
            ["STG-01", "시작: 어제부터", "배포 검증"]])
        self.assertTrue(window.my_empty_label.isHidden())

    def test_no_my_servers(self):
        window = self.signed_in()
        window.show_snapshot(Snapshot(SNAP.servers, "박영희", NOW))
        self.assertEqual(window.my_card_texts(), [])
        self.assertFalse(window.my_empty_label.isHidden())
        self.assertEqual(window.my_empty_label.text(), "사용 중인 서버가 없습니다")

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
        self.assertEqual(window.my_card_texts()[0][1], "13:05부터 2시간 0분째")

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
