import sys
import time
import uuid
import webbrowser

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from gsheet_desktop.account import Account
from gsheet_desktop.auth import post_form, refresh_tokens, run_login_flow
from gsheet_desktop.config import ConfigError, config_path, load_config
from gsheet_desktop.notify import Notifier
from gsheet_desktop.single_instance import SingleInstance
from gsheet_desktop.token_store import KeyringTokenStore
from gsheet_desktop.ui.main_window import MainWindow
from gsheet_desktop.ui.popup import PopupRequest, PopupWindow
from gsheet_desktop.ui.tray import TrayIcon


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


def _connect_account(app: QApplication, window: MainWindow) -> Account | None:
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
    previous = account.state()

    def show_state(state: str) -> None:
        nonlocal previous
        window.show_account_state(state, account.email())
        # 직접 연 브라우저에서 돌아왔을 때만 창을 앞으로 가져온다.
        # 자동 복원이 끝날 때 다른 프로그램의 입력을 방해하지 않기 위해서다.
        if previous == "signing_in" and state == "signed_in":
            window.show_and_raise()
        previous = state

    account.state_changed.connect(show_state)
    account.failed.connect(window.show_login_message)
    window.login_requested.connect(account.sign_in)
    window.login_cancel_requested.connect(account.cancel)
    window.login_retry_requested.connect(account.restore)
    window.logout_requested.connect(account.sign_out)
    # 로그인 중에 트레이에서 종료해도 대기 중인 임시 수신 주소를 닫는다.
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
        window = MainWindow(close_to_tray=True)
    else:
        tray = _NoTray()
        window = MainWindow()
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

    def ask_demo() -> None:
        # 같은 버튼을 여러 번 눌러도 각 질문을 따로 처리할 수 있게 새 ID를 만든다.
        notifier.ask(PopupRequest(
            uuid.uuid4().hex, "시험 질문", "응답 팝업이 잘 보이나요?", ("예", "아니오"), 30
        ))

    # 정보 알림 시험 버튼을 누르면 OS 알림과 목록에 같은 문구를 보낸다.
    window.info_demo_requested.connect(lambda: notifier.info("시험 알림입니다"))
    # 팝업 시험 버튼을 누르면 30초 동안 답할 수 있는 질문을 띄운다.
    window.ask_demo_requested.connect(ask_demo)
    # 사용자가 고른 답을 정보 알림으로 남긴다.
    notifier.answered.connect(
        lambda request_id, choice: notifier.info(f'시험 질문에 "{choice}"라고 답했습니다')
    )
    # 시간이 다 된 질문은 응답이 없었다고 알린다.
    notifier.expired.connect(lambda request_id: notifier.info("시험 질문이 응답 없이 끝났습니다"))

    window.show()
    account = _connect_account(app, window)
    if account is not None:
        account.restore()

    # 이벤트 루프는 tkinter의 mainloop()처럼 클릭이나 창 닫기 등의 이벤트를 기다리고
    # 처리한다. 트레이를 쓸 때는 창이 숨어도 종료 메뉴를 누를 때까지 계속 돈다.
    return app.exec()
