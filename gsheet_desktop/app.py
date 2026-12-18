import sys
import time
import webbrowser
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from gsheet_desktop import APP_TITLE
from gsheet_desktop.account import Account, restore_delay
from gsheet_desktop.actions import (
    ActionRunner, cancel_reservation, close_reservation, finish_use, request_check,
    reserve, respond_check, set_reason, start_use, take_turn,
)
from gsheet_desktop.alerts import (
    KIND_TIMEOUT, KIND_TURN_REPLY, REPLY_DONE, TURN_SKIP, TURN_USE, new_id, parse_alerts,
)
from gsheet_desktop.auth import AuthError, post_form, refresh_tokens, run_login_flow
from gsheet_desktop.autostart import system_autostart, wants_hidden
from gsheet_desktop.board import Snapshot, now_kst, parse_board
from gsheet_desktop.check_watch import CheckWatch
from gsheet_desktop.config import Config, ConfigError, ConfigMissing, config_path, load_config
from gsheet_desktop.notify import Notifier
from gsheet_desktop.poller import Poller, fetch_snapshot
from gsheet_desktop.settings import Settings, SettingsStore, open_store
from gsheet_desktop.sheets import (
    a1, append_values, batch_get, get_json, post_json, put_json, update_values,
)
from gsheet_desktop.single_instance import SingleInstance
from gsheet_desktop.token_store import KeyringTokenStore
from gsheet_desktop.turn_watch import Closing, TurnWatch
from gsheet_desktop.ui.main_window import MainWindow
from gsheet_desktop.ui.popup import PopupWindow
from gsheet_desktop.ui.settings_dialog import SettingsDialog
from gsheet_desktop.ui.theme import apply_theme
from gsheet_desktop.ui.tray import TrayIcon, make_icon
from gsheet_desktop.ui.update_dialog import update_message
from gsheet_desktop.usage_watch import UsageWatch
from gsheet_desktop.version import VersionResult, VersionStatus
from gsheet_desktop.version_watch import VersionWatch, fetch_version


class _NoTray:
    # 트레이가 없는 환경에서도 Notifier가 같은 방식으로 목록과 팝업을 갱신하게 한다.
    def notify(self, title: str, text: str) -> None:
        pass

    def set_pending(self, pending: bool) -> None:
        pass


class _LoginBrowser(QObject):
    url_ready = Signal(str)

    def open(self, url: str) -> bool:
        # 로그인 작업 스레드에서는 위젯을 직접 만지지 않고 화면 스레드로 주소를 보낸다.
        self.url_ready.emit(url)
        try:
            webbrowser.open(url)
        except Exception:
            # 기본 브라우저가 열리지 않아도 복사한 주소로 다른 브라우저에서 진행할 수 있다.
            pass
        return True


def _connect_account(app: QApplication, window: MainWindow, notifier: Notifier, config: Config,
                     store: SettingsStore, settings: Settings) -> Account:
    browser = _LoginBrowser(window)
    browser.url_ready.connect(window.show_login_url)
    account = Account(
        KeyringTokenStore(),
        login_flow=lambda cancel: run_login_flow(config, cancel, open_browser=browser.open),
        refresher=lambda rt: refresh_tokens(
            post_form, config.client_id, config.client_secret, rt, time.time()
        ),
    )
    settings_dialog: SettingsDialog | None = None
    # 매번 조회 직전에 접근 토큰을 얻어 오래 켜 두어도 만료 전에 갱신한다.
    poller = Poller(lambda: fetch_snapshot(
        config, account.access_token(), account.email() or "", get_json, datetime.now()
    ), interval_seconds=settings.poll_seconds)
    versions = VersionWatch(lambda: fetch_version(config, account.cached_access_token(), get_json))
    previous = account.state()
    # 숨김 시작 때도 로그인 복원이 끝날 때마다 다음 시도를 한 번만 예약한다.
    restore_timer = QTimer(window)
    restore_timer.setSingleShot(True)
    restore_attempts = 0
    runner = ActionRunner()
    usage_watch = UsageWatch(settings.usage_hours)
    check_watch = CheckWatch()
    turn_watch = TurnWatch()
    turn_watch.set_poll_seconds(settings.poll_seconds)
    latest: Snapshot | None = None
    session = object()

    def version_found(version: str) -> None:
        if not window.offer_update(version):
            notifier.os_only(update_message(version))

    def check_version() -> None:
        # 사용자가 직접 요청했을 때만 현황 조회처럼 만료된 토큰을 갱신한다.
        versions.check_now(lambda: fetch_version(config, account.access_token(), get_json))

    def version_checked(result: VersionResult, manual: bool) -> None:
        # 설정 창이 닫혔거나 수동 확인 도중 자동 결과가 먼저 도착하면 화면은 그대로 둔다.
        if settings_dialog is None or versions.checking:
            return
        settings_dialog.show_version_result(result)
        if manual and result.status == VersionStatus.NEW:
            window.offer_update(result.version, settings_dialog)

    def show_settings() -> None:
        nonlocal settings_dialog
        if settings_dialog is not None:
            settings_dialog.raise_()
            settings_dialog.activateWindow()
            return
        email = account.email()
        if account.state() != "signed_in" or not email:
            return
        text = f"로그인 계정: {latest.my_name} ({email})" if latest else f"로그인 계정: {email}"
        # 실행 파일을 옮기거나 OS에서 등록을 바꿀 수 있어 창을 열 때마다 다시 확인한다.
        auto = system_autostart()
        enabled = auto is not None and auto.is_enabled()
        dialog = SettingsDialog(settings, enabled, auto is not None, text, window)
        if versions.checking:
            dialog.show_checking()
        elif versions.result is not None:
            dialog.show_version_result(versions.result)

        def apply_settings(updated: Settings, start_on_login: bool) -> None:
            nonlocal settings, enabled
            if account.state() != "signed_in":
                return
            previous_theme = settings.theme
            settings = updated
            store.save(settings)
            if settings.theme != previous_theme:
                apply_theme(app, settings.theme)
                window.refresh_theme()
            usage_watch.set_interval(settings.usage_hours)
            turn_watch.set_poll_seconds(settings.poll_seconds)
            poller.set_interval(settings.poll_seconds)
            if auto is not None and start_on_login != enabled:
                try:
                    auto.set_enabled(start_on_login)
                except OSError:
                    # 나머지 설정은 이미 적용했다. 실패한 항목만 직전 상태로 되돌린다.
                    dialog.autostart_check.setChecked(enabled)
                    notifier.info("자동 실행을 설정하지 못했습니다.")
                    return
                enabled = start_on_login
            notifier.info("설정을 저장했습니다")

        def finish_settings() -> None:
            nonlocal settings_dialog
            window.detach_update_dialog(dialog)
            settings_dialog = None
            dialog.deleteLater()

        # open은 창을 띄운 뒤 바로 돌아온다. 설정을 고르는 동안에도 조회 결과를 받는다.
        settings_dialog = dialog
        dialog.check_requested.connect(check_version)
        dialog.apply_requested.connect(apply_settings)
        dialog.finished.connect(finish_settings)
        dialog.open()

    def action_io():
        # 쓰기 전 조회를 기다리는 사이에 재로그인하면 새 계정의 토큰으로
        # 이전 계정의 동작을 이어 가지 않도록 클릭 당시의 로그인을 기억한다.
        login = session

        def token():
            value = account.access_token()
            if login is not session:
                raise AuthError("other")
            return value

        def read():
            ranges = [a1(config.board_tab, "A2:E")]
            return parse_board(batch_get(get_json, token(), config.spreadsheet_id, ranges)[0])

        def write(cells, rows, option):
            update_values(put_json, token(), config.spreadsheet_id,
                          a1(config.board_tab, cells), rows, option)

        def read_alerts():
            ranges = [a1(config.alerts_tab, "A2:H")]
            return parse_alerts(batch_get(get_json, token(), config.spreadsheet_id, ranges)[0])

        def append(row):
            # 읽을 때는 제목을 건너뛰고, 추가할 때는 제목을 포함한 표의 끝을 찾는다.
            append_values(post_json, token(), config.spreadsheet_id,
                          a1(config.alerts_tab, "A:H"), [row])

        return read, write, read_alerts, append

    def start(name: str) -> None:
        if latest is None:
            return
        read, write, _, _ = action_io()
        my_name = latest.my_name
        runner.run(lambda: start_use(read, write, name, my_name, now_kst()),
                   f"{name}: 사용을 시작했습니다")

    def finish(name: str) -> None:
        if latest is None or runner.is_busy():
            return
        read, write, _, _ = action_io()
        my_name = latest.my_name
        # 쓰기 결과보다 주기 조회가 먼저 도착할 수도 있어 완료 의사를 먼저 기록한다.
        usage_watch.expect_release(name)
        runner.run(lambda: finish_use(read, write, name, my_name),
                   f"{name}: 사용을 완료했습니다", on_failure=lambda: usage_watch.cancel_expected(name))

    def save_reason(name: str, reason: str) -> None:
        if latest is None:
            return
        read, write, _, _ = action_io()
        my_name = latest.my_name
        runner.run(lambda: set_reason(read, write, name, my_name, reason),
                   f"{name}: 장기접속 사유를 저장했습니다")

    def send_check(name: str) -> None:
        if latest is None:
            return
        read, _, read_alerts, append = action_io()
        my_name = latest.my_name
        runner.run(lambda: request_check(read, read_alerts, append, name, my_name, now_kst(), new_id()),
                   f"{name}: 확인 요청을 보냈습니다")

    def answer_check(alert_id: str, choice: str) -> None:
        request = check_watch.request(alert_id)
        if request is None or latest is None:
            return
        check_watch.answered(alert_id)
        read, write, read_alerts, append = action_io()
        my_name = latest.my_name
        name = request.server

        def respond():
            respond_check(read, write, read_alerts, append, request, my_name, choice,
                          now_kst(), new_id())

        # 팝업은 표의 저장 버튼이 잠긴 동안에도 누를 수 있어 응답을 대기열에 넣는다.
        if choice == REPLY_DONE:
            usage_watch.expect_release(name)
            runner.enqueue(respond, f"{name}: 사용을 종료하고 답했습니다",
                           on_failure=lambda: usage_watch.cancel_expected(name))
        else:
            runner.enqueue(respond, f'{name}: "계속 사용 중"이라고 답했습니다')

    def make_reservation(name: str) -> None:
        if latest is None:
            return
        read, _, read_alerts, append = action_io()
        my_name = latest.my_name
        runner.run(lambda: reserve(read, read_alerts, append, name, my_name, now_kst(), new_id()),
                   f"{name}: 예약했습니다")

    def cancel_booking(name: str) -> None:
        if latest is None:
            return
        _, _, read_alerts, append = action_io()
        my_name = latest.my_name
        runner.run(lambda: cancel_reservation(read_alerts, append, name, my_name, now_kst(), new_id()),
                   f"{name}: 예약을 취소했습니다")

    def enqueue_closing(closing: Closing, message: str = "") -> None:
        if latest is None:
            return
        _, _, read_alerts, append = action_io()
        my_name = latest.my_name
        runner.enqueue(lambda: close_reservation(
            read_alerts, append, closing.reservation, my_name, closing.kind, closing.content,
            closing.receiver, now_kst(), new_id(),
        ), message)

    def answer_popup(alert_id: str, choice: str) -> None:
        # 한 창에 확인 요청과 차례가 함께 올 수 있어 팝업 ID로 원래 예약을 찾는다.
        reservation = turn_watch.request(alert_id)
        if reservation is None:
            answer_check(alert_id, choice)
            return
        if latest is None:
            return
        turn_watch.answered(alert_id)
        name = reservation.server
        if choice == TURN_USE:
            read, write, read_alerts, append = action_io()
            my_name = latest.my_name
            runner.enqueue(lambda: take_turn(
                read, write, read_alerts, append, reservation, my_name, now_kst(), new_id(),
            ), f"{name}: 사용을 시작했습니다")
        elif choice == TURN_SKIP:
            enqueue_closing(Closing(reservation, KIND_TURN_REPLY, TURN_SKIP, "-"),
                            f"{name}: 이번 차례를 넘겼습니다")

    def expire_popup(alert_id: str) -> None:
        reservation = turn_watch.request(alert_id)
        if reservation is None:
            # 확인 요청은 요청 시각으로 만료를 계산하므로 시트에 기록하지 않는다.
            check_watch.answered(alert_id)
            return
        turn_watch.expired(alert_id, now_kst())
        enqueue_closing(Closing(reservation, KIND_TIMEOUT, "-", reservation.sender))
        notifier.info(f"{reservation.server}: 응답이 없어 예약 차례가 넘어갔습니다")

    def action_result(message: str) -> None:
        window.finish_action_indicator()
        # 자동 마감은 결과를 조용히 다시 읽어 다음 사람의 차례를 판단한다.
        if message:
            notifier.info(message)
        poller.refresh_now()

    def cancel_actions() -> None:
        nonlocal latest, session
        if settings_dialog is not None:
            settings_dialog.reject()
        session = object()
        latest = None
        runner.cancel()
        usage_watch.reset()
        for alert_id in check_watch.reset() + turn_watch.reset():
            notifier.cancel(alert_id)

    def retry_restore() -> None:
        nonlocal restore_attempts
        if account.state() == "offline":
            restore_attempts += 1
            account.restore()

    def show_state(state: str) -> None:
        nonlocal previous, restore_attempts
        # 사용자가 먼저 다시 시도하면 대기 중인 타이머만 멈춘다. 수동 시도는 횟수에 넣지 않는다.
        restore_timer.stop()
        if state == "offline":
            restore_timer.start(restore_delay(restore_attempts) * 1000)
        elif state in ("signed_in", "signed_out"):
            restore_attempts = 0
        window.show_account_state(state, account.email())
        if state == "signed_in":
            poller.start()
            versions.start()
        else:
            versions.stop()
            # 이전 계정의 표와 카드를 다음 로그인까지 남겨 두지 않는다.
            cancel_actions()
            poller.stop()
            window.clear_board()
        # 자동 복원이 성공하면 트레이에 남고, 로그인이 만료되면 다시 로그인할 수 있게 한다.
        if state == "signed_out" or (previous == "signing_in" and state == "signed_in"):
            window.show_and_raise()
        previous = state

    # 로그인 상태가 바뀐 사이 도착한 결과는 로그인 화면에 표시하지 않는다.
    def show_snapshot(snapshot: Snapshot) -> None:
        nonlocal latest
        if account.state() == "signed_in":
            latest = snapshot
            window.show_snapshot(snapshot)
            now = now_kst()
            for message in usage_watch.check(snapshot, now):
                notifier.info(message)
            checks = check_watch.check(snapshot, now)
            turns = turn_watch.check(snapshot, now)
            for events in (checks, turns):
                for alert_id in events.cancel:
                    notifier.cancel(alert_id)
                for request in events.ask:
                    notifier.ask(request)
                for message in events.info:
                    notifier.info(message)
            for closing in turns.close:
                enqueue_closing(closing)

    def show_error(message: str) -> None:
        if account.state() == "signed_in":
            window.show_connection_error(message)

    window.start_requested.connect(start)
    window.finish_requested.connect(finish)
    window.reason_requested.connect(save_reason)
    window.check_requested.connect(send_check)
    window.reserve_requested.connect(make_reservation)
    window.reserve_cancel_requested.connect(cancel_booking)
    notifier.answered.connect(answer_popup)
    notifier.expired.connect(expire_popup)
    runner.busy_changed.connect(window.set_busy)
    runner.done.connect(action_result)
    runner.failed.connect(action_result)
    poller.snapshot_ready.connect(show_snapshot)
    poller.failed.connect(show_error)
    versions.found.connect(version_found)
    versions.checked.connect(version_checked)
    window.refresh_requested.connect(poller.refresh_now)
    window.settings_requested.connect(show_settings)
    restore_timer.timeout.connect(retry_restore)
    account.state_changed.connect(show_state)
    account.failed.connect(window.show_login_message)
    window.login_requested.connect(account.sign_in)
    window.login_cancel_requested.connect(account.cancel)
    window.login_retry_requested.connect(account.restore)
    window.logout_requested.connect(account.sign_out)
    # 계정 작업을 정리하기 전에 새 토큰을 요청할 수 있는 쓰기와 조회부터 멈춘다.
    app.aboutToQuit.connect(restore_timer.stop)
    app.aboutToQuit.connect(cancel_actions)
    app.aboutToQuit.connect(runner.shutdown)
    app.aboutToQuit.connect(poller.shutdown)
    app.aboutToQuit.connect(versions.shutdown)
    app.aboutToQuit.connect(account.shutdown)
    return account


def main() -> int:
    # QApplication은 모든 창의 입력과 화면 갱신을 관리하므로 창보다 먼저 하나만 만든다.
    app = QApplication(sys.argv)
    app.setApplicationName("gsheet-desktop")
    # Windows에서 표시 이름을 따로 지정하면 Qt가 '설정' 등 대화 상자 제목에도
    # 프로그램 이름을 덧붙인다. 이름이 필요한 창과 알림에만 APP_TITLE을 쓴다.
    app.setWindowIcon(make_icon(False))

    # 두 번째 실행은 기존 창을 깨웠으므로 별도의 창이나 트레이를 만들 필요가 없다.
    single = SingleInstance("gsheet-desktop")
    if not single.is_primary():
        return 0

    # 설정 파일 안내와 로그인 화면도 처음부터 저장해 둔 테마로 보인다.
    store = open_store()
    settings = store.load()
    apply_theme(app, settings.theme)

    # 창과 트레이를 변수에 보관하지 않으면 Python이 객체를 바로 정리할 수 있다.
    if QSystemTrayIcon.isSystemTrayAvailable():
        app.setQuitOnLastWindowClosed(False)
        tray = TrayIcon()
        tray.show()
        window = MainWindow(close_to_tray=True, clock=now_kst)
    else:
        tray = _NoTray()
        window = MainWindow(clock=now_kst)
    popup = PopupWindow()
    notifier = Notifier(tray, popup)

    # 신호는 ‘어떤 일이 일어났다’는 알림이고 슬롯은 그때 실행할 함수다.
    # tkinter의 command=처럼 connect로 연결하되 한 신호에 여러 함수를 붙일 수 있다.
    if isinstance(tray, TrayIcon):
        # 아이콘이나 OS 알림을 누르거나 열기를 고르면 메인 창을 앞으로 가져온다.
        tray.open_requested.connect(window.show_and_raise)
        # 로그인 전 창 닫기도 트레이 메뉴와 같은 종료 절차로 진행 중인 로그인을 정리한다.
        window.quit_requested.connect(tray.quit_requested)
        # quit()은 창 닫기를 먼저 시도해 팝업이 떠 있으면 메인 창의 숨기기 동작에
        # 막힐 수 있다. 명시적인 종료는 이벤트 루프를 끝내고 aboutToQuit에서 정리한다.
        tray.quit_requested.connect(lambda: app.exit(0))
        # 앱이 끝날 때 OS가 트레이에서 아이콘을 바로 지우게 한다.
        app.aboutToQuit.connect(tray.hide)
        # 창을 처음 숨겼을 때만 트레이에 남는다는 안내를 보낸다.
        window.hidden_to_tray.connect(
            lambda: tray.notify(APP_TITLE, "창을 닫아도 트레이에서 계속 실행됩니다."),
            Qt.ConnectionType.SingleShotConnection,
        )

    # 다른 실행에서 연결해 오면 기존 메인 창을 다시 연다.
    single.activated.connect(window.show_and_raise)
    # 정보 알림이 오면 메인 창의 목록에 한 줄을 더한다.
    notifier.history_added.connect(window.add_history)

    hidden = wants_hidden(sys.argv) and isinstance(tray, TrayIcon)
    if not hidden:
        window.show()
    account: Account | None = None
    path = config_path().absolute()

    def start_account() -> None:
        nonlocal account
        try:
            config = load_config(path)
        except ConfigMissing:
            window.show_config_needed(path)
            return
        except ConfigError as error:
            window.show_config_needed(path, error.reason)
            return

        # 설정을 읽은 뒤부터 재시도 신호는 계정 복구만 담당한다.
        window.login_retry_requested.disconnect(start_account)
        window.show_account_state("signed_out", None)
        account = _connect_account(app, window, notifier, config, store, settings)
        account.restore()

    window.login_retry_requested.connect(start_account)
    start_account()
    # 저장된 로그인이 없으면 처음부터 signed_out이라 상태 변경 신호가 오지 않는다.
    if hidden and (account is None or account.state() == "signed_out"):
        window.show()

    # 이벤트 루프는 tkinter의 mainloop()처럼 클릭이나 창 닫기 등의 이벤트를 기다리고
    # 처리한다. 트레이를 쓸 때는 창이 숨어도 종료 메뉴를 누를 때까지 계속 돈다.
    return app.exec()
