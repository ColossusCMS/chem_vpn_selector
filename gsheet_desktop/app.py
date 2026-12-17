import sys
import time
import webbrowser
from datetime import datetime

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from gsheet_desktop.account import Account
from gsheet_desktop.actions import ActionRunner, finish_use, set_reason, start_use
from gsheet_desktop.auth import AuthError, post_form, refresh_tokens, run_login_flow
from gsheet_desktop.board import Snapshot, now_kst, parse_board
from gsheet_desktop.config import ConfigError, config_path, load_config
from gsheet_desktop.notify import Notifier
from gsheet_desktop.poller import Poller, fetch_snapshot
from gsheet_desktop.sheets import a1, batch_get, get_json, put_json, update_values
from gsheet_desktop.single_instance import SingleInstance
from gsheet_desktop.token_store import KeyringTokenStore
from gsheet_desktop.ui.main_window import MainWindow
from gsheet_desktop.ui.popup import PopupWindow
from gsheet_desktop.ui.tray import TrayIcon
from gsheet_desktop.usage_watch import UsageWatch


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


def _connect_account(app: QApplication, window: MainWindow, notifier: Notifier) -> Account | None:
    try:
        config = load_config(config_path())
    except ConfigError as error:
        # 설정이 없을 때는 브라우저와 저장소 모두 건드리지 않고 원인만 알려 준다.
        message = str(error)
        window.show_login_message(message)
        window.login_requested.connect(lambda: window.show_login_message(message))
        return None

    browser = _LoginBrowser(window)
    browser.url_ready.connect(window.show_login_url)
    account = Account(
        KeyringTokenStore(),
        login_flow=lambda cancel: run_login_flow(config, cancel, open_browser=browser.open),
        refresher=lambda rt: refresh_tokens(
            post_form, config.client_id, config.client_secret, rt, time.time()
        ),
    )
    # 매번 조회 직전에 접근 토큰을 얻어 오래 켜 두어도 만료 전에 갱신한다.
    poller = Poller(lambda: fetch_snapshot(
        config, account.access_token(), account.email() or "", get_json, datetime.now()
    ))
    previous = account.state()
    runner = ActionRunner()
    watch = UsageWatch()
    latest: Snapshot | None = None
    session = object()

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

        return read, write

    def start(name: str) -> None:
        if latest is None:
            return
        read, write = action_io()
        my_name = latest.my_name
        runner.run(lambda: start_use(read, write, name, my_name, now_kst()),
                   f"{name}: 사용을 시작했습니다")

    def finish(name: str) -> None:
        if latest is None or runner.is_busy():
            return
        read, write = action_io()
        my_name = latest.my_name
        # 쓰기 결과보다 주기 조회가 먼저 도착할 수도 있어 완료 의사를 먼저 기록한다.
        watch.expect_release(name)
        runner.run(lambda: finish_use(read, write, name, my_name),
                   f"{name}: 사용을 완료했습니다", on_failure=lambda: watch.cancel_expected(name))

    def save_reason(name: str, reason: str) -> None:
        if latest is None:
            return
        read, write = action_io()
        my_name = latest.my_name
        runner.run(lambda: set_reason(read, write, name, my_name, reason),
                   f"{name}: 이유를 저장했습니다")

    def action_result(message: str) -> None:
        notifier.info(message)
        poller.refresh_now()

    def cancel_actions() -> None:
        nonlocal latest, session
        session = object()
        latest = None
        runner.cancel()
        watch.reset()

    def show_state(state: str) -> None:
        nonlocal previous
        window.show_account_state(state, account.email())
        if state == "signed_in":
            poller.start()
        else:
            # 이전 계정의 표와 카드를 다음 로그인까지 남겨 두지 않는다.
            cancel_actions()
            poller.stop()
            window.clear_board()
        # 직접 연 브라우저에서 돌아왔을 때만 창을 앞으로 가져온다.
        # 자동 복원이 끝날 때 다른 프로그램의 입력을 방해하지 않기 위해서다.
        if previous == "signing_in" and state == "signed_in":
            window.show_and_raise()
        previous = state

    # 로그인 상태가 바뀐 사이 도착한 결과는 로그인 화면에 표시하지 않는다.
    def show_snapshot(snapshot: Snapshot) -> None:
        nonlocal latest
        if account.state() == "signed_in":
            latest = snapshot
            window.show_snapshot(snapshot)
            for message in watch.check(snapshot, now_kst()):
                notifier.info(message)

    def show_error(message: str) -> None:
        if account.state() == "signed_in":
            window.show_connection_error(message)

    window.start_requested.connect(start)
    window.finish_requested.connect(finish)
    window.reason_requested.connect(save_reason)
    runner.busy_changed.connect(window.set_busy)
    runner.done.connect(action_result)
    runner.failed.connect(action_result)
    poller.snapshot_ready.connect(show_snapshot)
    poller.failed.connect(show_error)
    window.refresh_requested.connect(poller.refresh_now)
    account.state_changed.connect(show_state)
    account.failed.connect(window.show_login_message)
    window.login_requested.connect(account.sign_in)
    window.login_cancel_requested.connect(account.cancel)
    window.login_retry_requested.connect(account.restore)
    window.logout_requested.connect(account.sign_out)
    # 계정 작업을 정리하기 전에 새 토큰을 요청할 수 있는 쓰기와 조회부터 멈춘다.
    app.aboutToQuit.connect(cancel_actions)
    app.aboutToQuit.connect(runner.shutdown)
    app.aboutToQuit.connect(poller.shutdown)
    app.aboutToQuit.connect(account.shutdown)
    return account


def main() -> int:
    # QApplication은 모든 창의 입력과 화면 갱신을 관리하므로 창보다 먼저 하나만 만든다.
    app = QApplication(sys.argv)
    app.setApplicationName("gsheet-desktop")

    # 두 번째 실행은 기존 창을 깨웠으므로 별도의 창이나 트레이를 만들 필요가 없다.
    single = SingleInstance("gsheet-desktop")
    if not single.is_primary():
        return 0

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
        # 트레이 메뉴에서 종료를 고르면 이벤트 루프를 끝낸다.
        tray.quit_requested.connect(app.quit)
        # 앱이 끝날 때 OS가 트레이에서 아이콘을 바로 지우게 한다.
        app.aboutToQuit.connect(tray.hide)
        # 창을 처음 숨겼을 때만 트레이에 남는다는 안내를 보낸다.
        window.hidden_to_tray.connect(
            lambda: tray.notify("서버 현황", "창을 닫아도 트레이에서 계속 실행됩니다."),
            Qt.ConnectionType.SingleShotConnection,
        )

    # 다른 실행에서 연결해 오면 기존 메인 창을 다시 연다.
    single.activated.connect(window.show_and_raise)
    # 정보 알림이 오면 메인 창의 목록에 한 줄을 더한다.
    notifier.history_added.connect(window.add_history)

    window.show()
    account = _connect_account(app, window, notifier)
    if account is not None:
        account.restore()

    # 이벤트 루프는 tkinter의 mainloop()처럼 클릭이나 창 닫기 등의 이벤트를 기다리고
    # 처리한다. 트레이를 쓸 때는 창이 숨어도 종료 메뉴를 누를 때까지 계속 돈다.
    return app.exec()
