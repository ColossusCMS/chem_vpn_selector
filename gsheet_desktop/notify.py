from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from gsheet_desktop import APP_TITLE
from gsheet_desktop.ui.popup import PopupRequest, PopupWindow


class Notifier(QObject):
    answered = Signal(str, str)
    expired = Signal(str)
    history_added = Signal(str, str)

    def __init__(
        self,
        tray,
        popup: PopupWindow,
        clock: Callable[[], datetime] = datetime.now,
        alert: Callable[[], None] = QApplication.beep,
    ):
        super().__init__()
        self._tray = tray
        self._popup = popup
        # 실제 실행 시에는 현재 시각을 쓰고 테스트에서는 정해 둔 시각을 쓴다.
        self._clock = clock
        self._alert = alert

        # 호출하는 쪽이 팝업의 내부 구조를 몰라도 결과를 받을 수 있게 전달한다.
        popup.answered.connect(self.answered)
        popup.expired.connect(self.expired)
        popup.count_changed.connect(self._update_pending)

    def _update_pending(self, count: int) -> None:
        # 여러 건 중 하나만 답했다면 빨간 점을 유지한다.
        self._tray.set_pending(count > 0)

    def os_only(self, text: str) -> None:
        self._tray.notify(APP_TITLE, text)

    def info(self, text: str) -> None:
        # OS에서 알림을 차단했더라도 메인 창에서는 읽을 수 있게 한다.
        self.os_only(text)
        self.history_added.emit(self._clock().strftime("%H:%M"), text)

    def ask(self, request: PopupRequest) -> None:
        # 이미 떠 있는 질문이 다시 들어와도 알림음이 반복되지 않게 한다.
        if request.request_id in self._popup.request_ids():
            return
        # OS 배너가 응답 버튼을 가리므로 팝업을 띄운 뒤 소리로만 알린다.
        self._popup.add_request(request)
        self._alert()

    def cancel(self, request_id: str) -> None:
        self._popup.remove_request(request_id)
