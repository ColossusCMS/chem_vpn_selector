from collections import defaultdict, deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QCloseEvent, QHideEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMainWindow,
    QScrollArea, QSizePolicy, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from gsheet_desktop import window_title
from gsheet_desktop.alerts import Alert, reservation_queues, waiting_servers
from gsheet_desktop.board import (
    STATUS_FREE, STATUS_IN_USE, Server, Snapshot, is_mine, my_servers, started_label,
)
from gsheet_desktop.ui import theme
from gsheet_desktop.ui.icons import ActionButton, IconButton, ProcessingLabel
from gsheet_desktop.ui.login_view import LoginView
from gsheet_desktop.ui.update_dialog import UpdateDialog


def initial_size(available: QSize) -> QSize:
    # Qt가 제공하는 작업 영역은 이미 배율이 반영된 논리 픽셀이다.
    limit = QSize(available.width() * theme.SCREEN_PERCENT // 100,
                  available.height() * theme.SCREEN_PERCENT // 100)
    return QSize(*theme.WINDOW_SIZE).boundedTo(limit)


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setObjectName("heading")
    return label


class _ElidedLabel(QLabel):
    """인사말과 서버 이름은 옆 정보를 밀지 않게 한 줄만 쓰고 툴팁에 원문을 남긴다."""

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_full_text(self, text: str) -> None:
        self.setToolTip(text)
        if self.isVisible():
            self._fit_text()
        else:
            self.setText(self.toolTip())

    def showEvent(self, event: QShowEvent) -> None:
        # 처음 표시될 때와 재로그인할 때 모두 레이아웃이 정한 너비를 쓴다.
        super().showEvent(event)
        self._fit_text()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_text()

    def _fit_text(self) -> None:
        self.setText(self.fontMetrics().elidedText(self.toolTip(), Qt.ElideRight, self.contentsRect().width()))


class _GreetingLabel(_ElidedLabel):
    def show_greeting(self, email: str, name: str = "") -> None:
        who = f"{name}({email})" if name else email
        self.set_full_text(f"{who}님, 안녕하세요!" if email else "")


class _ServerCard(QFrame):
    reason_requested = Signal(str, str)
    finish_requested = Signal(str)

    def __init__(self, server: Server, compact: bool):
        super().__init__()
        self.server = server
        self._busy = False
        self.setObjectName("serverCard")
        self.setFixedWidth(theme.CARD_WIDTH)
        layout = QVBoxLayout(self)
        self.set_compact(compact)
        title = QHBoxLayout()
        self.name_label = _ElidedLabel()
        self.name_label.setObjectName("heading")
        self.name_label.set_full_text(server.name)
        title.addWidget(self.name_label, 1)
        self.queue_label = QLabel("대기 없음")
        self.queue_label.setObjectName("queue")
        title.addWidget(self.queue_label)
        layout.addLayout(title)
        self.time_label = QLabel()
        self.time_label.setTextFormat(Qt.PlainText)
        layout.addWidget(self.time_label)

        caption = QLabel("장기접속 사유")
        caption.setObjectName("reasonCaption")
        layout.addWidget(caption)
        reason = QHBoxLayout()
        reason.setSpacing(theme.GAP)
        self.reason_edit = QLineEdit()
        caption.setBuddy(self.reason_edit)
        self.reason_edit.setFixedHeight(theme.CARD_CONTROL_HEIGHT)
        self.reason_edit.setMaxLength(200)
        self.reason_edit.setText(server.reason)
        self.save_button = ActionButton("저장")
        self.save_button.setFixedSize(theme.SAVE_WIDTH, theme.CARD_CONTROL_HEIGHT)
        self.save_button.setProperty("variant", "primary")
        reason.addWidget(self.reason_edit, 1)
        reason.addWidget(self.save_button)
        layout.addLayout(reason)
        self.reason_edit.textChanged.connect(self._update_save)
        self.reason_edit.returnPressed.connect(self._save)
        self.save_button.clicked.connect(self._save)
        self._update_save()

        layout.addSpacing(theme.FINISH_GAP)
        self.finish_button = ActionButton("사용 완료")
        self.finish_button.setFixedHeight(theme.CARD_CONTROL_HEIGHT)
        self.finish_button.setProperty("variant", "danger")
        self.finish_button.clicked.connect(self._finish)
        layout.addWidget(self.finish_button)

    def set_compact(self, compact: bool) -> None:
        self.setFixedHeight(theme.COMPACT_CARD_HEIGHT if compact else theme.CARD_HEIGHT)
        margins = theme.COMPACT_CARD_MARGINS if compact else theme.CARD_MARGINS
        self.layout().setContentsMargins(*margins)
        self.layout().setSpacing(theme.COMPACT_CARD_GAP if compact else theme.TIGHT)

    def show_queue(self, count: int) -> None:
        label = self.queue_label
        label.setText(f"대기 {count}명" if count else "대기 없음")
        # 재사용 중인 카드에서 대기 유무가 바뀔 때만 QSS를 다시 적용한다.
        if bool(label.property("waiting")) != bool(count):
            label.setProperty("waiting", bool(count))
            label.style().unpolish(label)
            label.style().polish(label)
            label.update()

    def _finish(self) -> None:
        self.finish_requested.emit(self.server.name)

    def _save(self) -> None:
        # Enter 키로도 버튼을 누를 때와 같은 조건에서만 저장한다.
        if self.save_button.isEnabled():
            self.reason_requested.emit(self.server.name, self.reason_edit.text().strip())

    def _update_save(self) -> None:
        changed = self.reason_edit.text().strip() != self.server.reason
        self.save_button.setEnabled(changed and not self._busy)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.finish_button.setEnabled(not busy)
        self._update_save()

    def show_server(self, server: Server) -> None:
        # 직전 시트 값과 다른 글자는 입력 중인 초안이다. setText를 호출하면
        # 커서와 선택 영역도 초기화되므로 실제로 갱신할 때만 호출한다.
        previous = self.server.reason
        self.server = server
        if self.reason_edit.text() == previous and previous != server.reason:
            self.reason_edit.setText(server.reason)
        self._update_save()

    def refresh_elapsed(self, now: datetime) -> None:
        text = started_label(self.server.started, now)
        self.time_label.setText(text or f"시작: {self.server.started}")


class _BoardLists(QWidget):
    """작은 창에서도 마지막 줄 버튼이 반만 보이지 않도록 표를 행 단위로 맞춘다."""

    def __init__(self, table: QTableWidget, history: QListWidget):
        super().__init__()
        self._table = table
        self._column_widths = ()
        self._name_width = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(table, 1)
        self._heading = _heading("알림")
        self._heading.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout.addWidget(self._heading)
        # 목록의 기본 권장 크기가 표를 밀어내지 않게 한 줄만 먼저 확보한다.
        history.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        history.setMinimumHeight(theme.HISTORY_MIN_HEIGHT)
        layout.addWidget(history)

    def fit_server_names(self) -> None:
        # 글자 수가 같아도 글꼴과 철자에 따라 폭이 다르다. 긴 이름 하나가
        # 사유 칸을 모두 차지하지 않도록 기준 안의 이름만 여백을 포함해 잰다.
        table = self._table
        # 첫 조회가 창 표시보다 빠른 경우에도 테마의 글꼴과 여백으로 계산한다.
        table.ensurePolished()
        self._name_width = 0
        for row in range(table.rowCount()):
            name = table.item(row, 0).text()
            limit = theme.SERVER_ASCII_LIMIT if name.isascii() else theme.SERVER_NAME_LIMIT
            if len(name) <= limit:
                hint = table.sizeHintForIndex(table.model().index(row, 0))
                self._name_width = max(self._name_width, hint.width())
        self._fit_columns()

    def _fit_columns(self) -> None:
        widths = theme.board_column_widths(self.width(), self._name_width)
        # 폭 규칙이 달라진 열만 조정해 사용자가 바꾼 다른 열의 너비를 유지한다.
        for column, width in enumerate(widths):
            if width is not None and (not self._column_widths or self._column_widths[column] != width):
                self._table.setColumnWidth(column, width)
        self._column_widths = widths

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_columns()
        table = self._table
        # 머리글은 글꼴과 OS에 따라 높이가 달라지므로 실제 권장 높이를 뺀다.
        frame = table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth()
        table.setMinimumHeight(frame + theme.ROW_HEIGHT)
        reserved = (self._heading.sizeHint().height() + 2 * self.layout().spacing()
                    + theme.HISTORY_MIN_HEIGHT)
        rows = (self.height() - reserved - frame) // theme.ROW_HEIGHT
        table.setMaximumHeight(frame + max(1, min(rows, theme.VISIBLE_ROWS)) * theme.ROW_HEIGHT)


class MainWindow(QMainWindow):
    hidden_to_tray = Signal()
    quit_requested = Signal()
    refresh_requested = Signal()
    settings_requested = Signal()
    start_requested = Signal(str)
    check_requested = Signal(str)
    reserve_requested = Signal(str)
    reserve_cancel_requested = Signal(str)
    finish_requested = Signal(str)
    reason_requested = Signal(str, str)
    login_requested = Signal()
    login_cancel_requested = Signal()
    login_retry_requested = Signal()
    logout_requested = Signal()

    def __init__(self, close_to_tray: bool = False, clock: Callable[[], datetime] = datetime.now):
        super().__init__()
        self._clock = clock
        self._busy = False
        self._request_button: ActionButton | None = None
        self._working_button: ActionButton | None = None
        self._working_key: tuple[str, str, str] | None = None
        self._refresh_until = 0.0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(theme.SPIN_INTERVAL_MS)
        self._spin_timer.timeout.connect(self._advance_spin)
        self._email = ""
        self._close_to_tray = close_to_tray
        self._account_state = "signed_out"
        self._update_dialog: UpdateDialog | None = None
        self._pending_version: str | None = None
        self.setWindowTitle(window_title())
        # 처음 크기만 정해 두면 사용자가 나중에 자유롭게 창 크기를 바꿀 수 있다.
        self.resize(initial_size(self.screen().availableGeometry().size()))
        self.setMinimumWidth(min(theme.MIN_WINDOW_WIDTH, self.width()))
        self.setMinimumHeight(min(theme.MIN_WINDOW_HEIGHT, self.height()))

        # QStackedWidget은 여러 화면을 겹쳐 두고 한 번에 하나만 보여 준다.
        # 로그인 화면을 먼저 넣어 계정 확인 전에는 본문이 잠깐이라도 보이지 않게 한다.
        self._pages = QStackedWidget()
        self.setCentralWidget(self._pages)
        self.login_view = LoginView()
        self._pages.addWidget(self.login_view)
        self.login_view.login_requested.connect(self.login_requested)
        self.login_view.cancel_requested.connect(self.login_cancel_requested)
        self.login_view.retry_requested.connect(self.login_retry_requested)

        # 작은 화면에서 경고까지 나타나도 내용의 최소 높이가 창을 화면 밖으로
        # 키우지 않도록, 한 줄조차 들어가지 않을 때만 전체 세로 스크롤을 허용한다.
        self._content = QScrollArea()
        self._content.setObjectName("boardArea")
        self._content.setFrameShape(QFrame.NoFrame)
        self._content.setWidgetResizable(True)
        self._content.setFocusPolicy(Qt.NoFocus)
        body = QWidget()
        body.setObjectName("boardBody")
        self._content.setWidget(body)
        self._pages.addWidget(self._content)
        self._build_board()
        self._fit_board_spacing()

    def _build_board(self) -> None:
        layout = QVBoxLayout(self._content.widget())

        account = self._account_row = QHBoxLayout()
        self.account_label = _GreetingLabel()
        self.account_label.setObjectName("account")
        self.processing_label = ProcessingLabel()
        self.last_fetch_label = QLabel()
        self.last_fetch_label.setObjectName("secondary")
        self.refresh_button = IconButton("새로 고침", "refresh")
        self.refresh_button.clicked.connect(self._request_refresh)
        self.settings_button = IconButton("설정", "settings")
        self.settings_button.clicked.connect(self.settings_requested)
        self.logout_button = IconButton("로그아웃", "logout")
        self.logout_button.clicked.connect(self.logout_requested)
        account.addWidget(self.account_label, 1)
        account.addWidget(self.processing_label)
        account.addSpacing(theme.TIGHT)
        account.addWidget(self.last_fetch_label)
        account.addSpacing(theme.GAP)
        for button in (self.refresh_button, self.settings_button, self.logout_button):
            button.setMinimumSize(*theme.TOOL_SIZE)
            account.addWidget(button)
        layout.addLayout(account)

        self.connection_label = QLabel()
        self.connection_label.setTextFormat(Qt.PlainText)
        self.connection_label.setWordWrap(True)
        self.connection_label.setObjectName("warning")
        layout.addWidget(self.connection_label)

        layout.addWidget(_heading("내가 사용 중인 서버"))
        # 카드가 많아져도 표를 아래로 밀지 않도록 가로 스크롤 영역에 모은다.
        self._card_area = QScrollArea()
        self._card_area.setObjectName("cardArea")
        self._card_area.setFrameShape(QFrame.NoFrame)
        self._card_area.setWidgetResizable(True)
        self._card_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        strip = QWidget()
        strip.setObjectName("cardStrip")
        self._cards_layout = QHBoxLayout(strip)
        inset = theme.CARD_INSET
        self._cards_layout.setContentsMargins(inset, inset, inset, inset)
        self._cards_layout.setSpacing(theme.CARD_GAP)
        self.my_empty_label = QLabel("사용 중인 서버가 없습니다")
        self.my_empty_label.setObjectName("emptyCards")
        self.my_empty_label.setAlignment(Qt.AlignCenter)
        self._cards_layout.addWidget(self.my_empty_label, 1)
        # 빈 안내가 숨겨지면 끝의 여백이 늘어나 카드가 왼쪽부터 모인다.
        self._cards_layout.addStretch()
        self._card_area.setWidget(strip)
        self._card_area.ensurePolished()
        self._compact = None
        self._cards: list[_ServerCard] = []
        layout.addWidget(self._card_area)

        layout.addWidget(_heading("서버 현황"))
        # QTableWidget은 행과 열마다 QTableWidgetItem을 넣는 표다.
        # 시트와 내용이 달라지지 않도록 셀 편집을 막고 한 줄씩만 선택하게 한다.
        table = self.server_table = QTableWidget(0, 7)
        table.setItemDelegate(theme.BoardItemDelegate(table))
        reason_title = "장기접속 사유(~종료예정일시)"
        table.setHorizontalHeaderLabels(["서버", "상태", "사용자", "시작 시각", reason_title, "예약", "동작"])
        # 좁은 창에서 말줄임된 머리글도 마우스를 올리면 끝까지 읽을 수 있다.
        table.horizontalHeaderItem(4).setToolTip(reason_title)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(theme.ROW_HEIGHT)
        header = table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignCenter)
        header.setTextElideMode(Qt.ElideRight)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.history_list = QListWidget()
        theme.use_fusion(table, self.history_list)
        self._lists = _BoardLists(table, self.history_list)
        layout.addWidget(self._lists, 1)

        # 조회가 실패한 동안에도 마지막으로 확인한 카드의 경과 시간은 계속 흐른다.
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(30_000)
        self._elapsed_timer.timeout.connect(self.refresh_elapsed)
        self.clear_board()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_board_spacing()

    def _fit_board_spacing(self) -> None:
        # 배율이 높은 작은 화면에서는 카드 안팎의 여백을 줄여 표 한 줄을 확보한다.
        compact = self.height() < theme.COMPACT_HEIGHT
        if self._compact == compact:
            return
        self._compact = compact
        # 카드 수에 관계없이 가로 막대와 테두리 자리까지 미리 확보한다.
        height = theme.COMPACT_CARD_HEIGHT if compact else theme.CARD_HEIGHT
        bar_height = self._card_area.horizontalScrollBar().sizeHint().height()
        self._card_area.setFixedHeight(
            height + 2 * (theme.CARD_INSET + self._card_area.frameWidth()) + bar_height
        )
        for card in self._cards:
            card.set_compact(compact)
        layout = self._content.widget().layout()
        margins = theme.COMPACT_MARGINS if compact else theme.BOARD_MARGINS
        layout.setContentsMargins(*margins)
        gap = theme.COMPACT_GAP if compact else theme.BOARD_GAP
        padding = 0 if compact else theme.ACCOUNT_PADDING
        self._account_row.setContentsMargins(0, padding, 0, padding)
        layout.setSpacing(gap)
        self._lists.layout().setSpacing(gap)

    def show_snapshot(self, snapshot: Snapshot) -> None:
        self._stop_refresh()
        self.account_label.show_greeting(self._email, snapshot.my_name if snapshot.name_from_roster else "")
        self.last_fetch_label.setText(f"마지막 조회 {snapshot.fetched_at:%H:%M:%S}")
        self.connection_label.hide()
        self._show_cards(my_servers(snapshot))
        queues = reservation_queues(snapshot.alerts)
        for card in self._cards:
            card.show_queue(len(queues.get(card.server.name, ())))
        self._show_rows(snapshot, queues)
        if self._working_key:
            self._restore_working_button()

    def refresh_theme(self) -> None:
        # 다시 조회하거나 카드를 만들면 선택한 줄이나 작성 중인 사유를 잃을 수 있다.
        # 스타일시트가 직접 칠하지 않는 그림과 표 항목만 갱신한다.
        for button in (self.refresh_button, self.settings_button, self.logout_button):
            button.refresh_icon()
        table = self.server_table
        for row in range(table.rowCount()):
            for column in range(table.columnCount()):
                item = table.item(row, column)
                if item is not None:
                    theme.style_board_item(item, column)

    def _show_rows(self, snapshot: Snapshot, queues: dict[str, tuple[Alert, ...]]) -> None:
        table = self.server_table
        waiting = waiting_servers(snapshot.alerts, snapshot.my_name, self._clock())
        # 줄이 추가되거나 순서가 달라져도 같은 서버를 계속 선택한다.
        selected = table.selectionModel().selectedRows()
        name = selected[0].data() if selected else None
        top = table.verticalScrollBar().value()
        left = table.horizontalScrollBar().value()
        table.setRowCount(len(snapshot.servers))
        table.clearSelection()
        for row, server in enumerate(snapshot.servers):
            user = "나" if is_mine(server, snapshot.my_name) else server.user
            queue = queues.get(server.name, ())
            position = next((i for i, a in enumerate(queue, 1) if a.sender == snapshot.my_name), None)
            text = f"내가 {position}번" if position else (f"{len(queue)}명" if queue else "-")
            values = (server.name, server.status, user, server.started, server.reason, text)
            for column, text in enumerate(values):
                item = table.item(row, column)
                if item is not None and item.text() == text:
                    continue
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                theme.style_board_item(item, column)
                table.setItem(row, column, item)
            self._show_action(row, server, snapshot.my_name, server.name in waiting, position is not None)
            if server.name == name:
                table.selectRow(row)
                name = None
        self._lists.fit_server_names()
        # selectRow는 선택한 줄로 스크롤할 수 있어 마지막에 위치를 복원한다.
        table.verticalScrollBar().setValue(top)
        table.horizontalScrollBar().setValue(left)

    def action_button(self, row: int) -> ActionButton | None:
        cell = self.server_table.cellWidget(row, 6)
        return cell.findChild(ActionButton, "action") if cell else None

    def reserve_button(self, row: int) -> ActionButton | None:
        cell = self.server_table.cellWidget(row, 6)
        return cell.findChild(ActionButton, "reserve") if cell else None

    def _show_action(self, row: int, server: Server, my_name: str, waiting: bool, reserved: bool) -> None:
        mine = is_mine(server, my_name)
        other = server.status == STATUS_IN_USE and not mine and server.user not in ("", "-")
        buttons = []
        if server.status == STATUS_FREE:
            buttons.append(("action", "사용 시작", self.start_requested))
        elif mine:
            buttons.append(("action", "사용 완료", self.finish_requested))
        elif other:
            buttons.append(("action", "응답 대기 중" if waiting else "확인 요청", self.check_requested))

        if reserved and not mine:
            buttons.append(("reserve", "예약 취소", self.reserve_cancel_requested))
        elif other:
            buttons.append(("reserve", "예약", self.reserve_requested))

        # 한 칸에 두 버튼을 나란히 놓는다. 서버와 동작이 그대로면 조회 때마다 다시 만들지 않는다.
        old = self.server_table.cellWidget(row, 6)
        if not buttons:
            if old is not None:
                self.server_table.removeCellWidget(row, 6)
            return
        labels = [label for _, label, _ in buttons]
        if old and old.property("serverName") == server.name and old.property("labels") == labels:
            return
        cell = QWidget()
        cell.setProperty("serverName", server.name)
        cell.setProperty("labels", labels)
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(*theme.ACTION_MARGINS)
        layout.setSpacing(theme.ACTION_GAP)
        for role, label, signal in buttons:
            button = ActionButton(label)
            button.setObjectName(role)
            button.setProperty("variant", theme.action_variant(label))
            # 포커스를 가진 버튼이 비활성화되면 Qt가 다음 줄로 선택을 옮긴다.
            button.setFocusPolicy(Qt.NoFocus)
            button.setEnabled(label != "응답 대기 중")
            # 같은 칸의 두 버튼이 반복문의 마지막 신호를 공유하지 않게 한다.
            button.request_signal = signal
            button.clicked.connect(self._request_row)
            layout.addWidget(button)
        cell.setEnabled(not self._busy)
        self.server_table.setCellWidget(row, 6, cell)

    @Slot()
    def _request_row(self) -> None:
        # 버튼은 동작 칸 안에 들어 있으므로 칸의 현재 위치로 줄을 찾는다.
        button = self.sender()
        cell = button.parentWidget()
        row = self.server_table.rowAt(cell.geometry().center().y())
        if row >= 0:
            self.server_table.selectRow(row)
        self._request(button, button.request_signal, cell.property("serverName"))

    @Slot(str)
    def _request_finish(self, name: str) -> None:
        self._request(self.sender().finish_button, self.finish_requested, name)

    @Slot(str, str)
    def _request_save(self, name: str, reason: str) -> None:
        self._request(self.sender().save_button, self.reason_requested, name, reason)

    def _request(self, button: ActionButton, signal, name: str, *args: str) -> None:
        # 같은 화면 스레드에서 runner가 요청을 수락하면 emit이 끝나기 전에
        # set_busy(True)가 불린다. 거절된 요청을 다음 자동 처리에 넘기지 않는다.
        if self._busy:
            return
        self._request_button = button
        try:
            signal.emit(name, *args)
        finally:
            self._request_button = None

    def set_busy(self, busy: bool) -> None:
        if busy == self._busy:
            return
        self._busy = busy
        self.processing_label.setVisible(busy)
        if busy and self._request_button:
            button = self._request_button
            parent = button.parentWidget()
            if isinstance(parent, _ServerCard):
                self._working_key = ("card", parent.server.name, button.text())
            else:
                self._working_key = ("table", parent.property("serverName"), button.text())
            self._working_button = button
            button.angle = self.processing_label.angle
        elif not busy:
            self.finish_action_indicator()
        self._sync_spin_timer()
        for row in range(self.server_table.rowCount()):
            cell = self.server_table.cellWidget(row, 6)
            if cell is not None:
                # 칸 전체를 잠그면 다시 풀 때 응답 대기 중인 버튼은 계속 비활성 상태다.
                cell.setEnabled(not busy)
        for card in self._cards:
            card.set_busy(busy)

    def _restore_working_button(self) -> None:
        # 같은 서버의 '사용 완료'도 표와 카드 양쪽에 있으므로 출처를 구분한다.
        source, name, label = self._working_key
        if source == "card":
            candidates = (b for card in self._cards if card.server.name == name
                          for b in (card.save_button, card.finish_button))
        else:
            candidates = (b for row in range(self.server_table.rowCount())
                          if self.server_table.item(row, 0).text() == name
                          for b in (self.action_button(row), self.reserve_button(row)))
        # 같은 이름이 중복된 경우에도 방금 누른 위젯이 남아 있으면 그대로 쓴다.
        # 교체된 위젯은 Qt가 삭제하므로 새 표에 있는 버튼만 다시 그린다.
        matches = [b for b in candidates if b and b.text() == label]
        if self._working_button in matches:
            return
        self._working_button = matches[0] if len(matches) == 1 else None
        if self._working_button:
            self._working_button.angle = self.processing_label.angle
            self._working_button.update()

    def finish_action_indicator(self) -> None:
        # 팝업 응답이 대기 중이면 busy는 계속 참이어도 누른 버튼의 일은 끝났다.
        if self._working_button:
            self._working_button.angle = None
            self._working_button.update()
        self._working_button = None
        self._working_key = None

    def _request_refresh(self) -> None:
        self._refresh_until = monotonic() + theme.REFRESH_LIMIT_SECONDS
        self.refresh_button.angle = self.processing_label.angle
        self.refresh_button.update()
        self._sync_spin_timer()
        self.refresh_requested.emit()

    def _stop_refresh(self) -> None:
        if self._refresh_until:
            self._refresh_until = 0.0
            self.refresh_button.angle = None
            self.refresh_button.update()
            self._sync_spin_timer()

    def _clear_indicators(self) -> None:
        # 조회 오류와 쓰기의 완료는 독립적이다. 버튼 잠금은 runner가 풀 때까지 유지한다.
        self.finish_action_indicator()
        self.processing_label.hide()
        self._stop_refresh()
        self._sync_spin_timer()

    def _sync_spin_timer(self) -> None:
        visible = self.isVisible() and not self.isMinimized()
        if visible and (self._refresh_until or not self.processing_label.isHidden()):
            if not self._spin_timer.isActive():
                self._spin_timer.start()
        else:
            self._spin_timer.stop()

    def _advance_spin(self) -> None:
        if self._refresh_until and monotonic() >= self._refresh_until:
            self._stop_refresh()
        angle = (self.processing_label.angle + theme.SPIN_STEP) % 360
        self.processing_label.angle = angle
        if self.processing_label.isVisible():
            self.processing_label.update()
        for button in (self._working_button, self.refresh_button):
            if button and button.angle is not None:
                button.angle = angle
                button.update()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._refresh_until and monotonic() >= self._refresh_until:
            self._stop_refresh()
        self._sync_spin_timer()
        if self._pending_version:
            # 트레이에서 메인 창을 앞으로 가져오는 작업이 끝나야 안내가 그 위에 뜬다.
            QTimer.singleShot(0, self, self._show_pending_update)

    def offer_update(self, version: str, settings: QWidget | None = None) -> bool:
        self._pending_version = version
        return self._show_pending_update(settings)

    def _show_pending_update(self, settings: QWidget | None = None) -> bool:
        if not self._pending_version or not self.isVisible() or self.isMinimized():
            return False
        if self._update_dialog is None:
            self._update_dialog = UpdateDialog(self._pending_version, settings or self)
        else:
            self._update_dialog.set_version(self._pending_version)
            # 설정 창은 메인 창의 입력을 막는다. 수동 안내는 설정 창 위에서 조작할 수 있게 한다.
            if settings is not None and self._update_dialog.parentWidget() is not settings:
                self._update_dialog.setParent(settings, self._update_dialog.windowFlags())
        self._pending_version = None
        # QDialog.open()은 부모 창의 입력을 막으므로 메인 창도 조작할 수 있도록 show를 쓴다.
        if not self._update_dialog.isVisible():
            self._update_dialog.show()
        if settings is not None:
            self._update_dialog.raise_()
            self._update_dialog.activateWindow()
        return True

    def detach_update_dialog(self, settings: QWidget) -> None:
        # 설정 창이 삭제되어도 다음 자동 확인에서 같은 안내 창을 쓸 수 있게 한다.
        if self._update_dialog is not None and self._update_dialog.parentWidget() is settings:
            self._update_dialog.setParent(self, self._update_dialog.windowFlags())

    def hideEvent(self, event: QHideEvent) -> None:
        if self._update_dialog is not None:
            self._update_dialog.hide()
        self._spin_timer.stop()
        super().hideEvent(event)

    def _show_cards(self, servers: tuple[Server, ...]) -> None:
        # 같은 이름의 카드를 시트 순서대로 하나씩 재사용해 중복된 줄도 모두 보여 준다.
        available = defaultdict(deque)
        for card in self._cards:
            available[card.server.name].append(card)
        self._cards = []
        for index, server in enumerate(servers):
            if available[server.name]:
                card = available[server.name].popleft()
                card.show_server(server)
            else:
                card = _ServerCard(server, self._compact)
                card.finish_requested.connect(self._request_finish)
                card.reason_requested.connect(self._request_save)
                card.set_busy(self._busy)
            if self._cards_layout.indexOf(card) != index:
                self._cards_layout.insertWidget(index, card)
            self._cards.append(card)
        for unused in available.values():
            for card in unused:
                self._cards_layout.removeWidget(card)
                card.hide()
                card.deleteLater()
        self.my_empty_label.setVisible(not servers)
        if servers:
            self.refresh_elapsed()
            if not self._elapsed_timer.isActive():
                self._elapsed_timer.start()
        else:
            self._elapsed_timer.stop()

    def refresh_elapsed(self) -> None:
        now = self._clock()
        for card in self._cards:
            card.refresh_elapsed(now)

    def my_cards(self) -> list[_ServerCard]:
        return list(self._cards)

    def my_card_texts(self) -> list[list[str]]:
        return [[card.server.name, card.time_label.text(), card.reason_edit.text()]
                for card in self._cards]

    def show_connection_error(self, message: str) -> None:
        self._clear_indicators()
        # 연결이 끊겨도 직전 표와 마지막 성공 시각은 판단에 필요하므로 남겨 둔다.
        self.connection_label.setText(f"연결 끊김: {message}")
        self.connection_label.show()

    def clear_board(self) -> None:
        self._clear_indicators()
        self.server_table.setRowCount(0)
        self._show_cards(())
        self.connection_label.clear()
        self.connection_label.hide()
        self.last_fetch_label.setText("조회 중…")
        self.account_label.show_greeting(self._email)

    def show_account_state(self, state: str, email: str | None) -> None:
        self._account_state = state
        # 본문으로 전환할 때도 로그인 화면이 이전 시도의 주소를 버리도록 알린다.
        self._email = email or ""
        self.login_view.set_state(state)
        if state == "signed_in":
            self.account_label.show_greeting(self._email)
            self._pages.setCurrentWidget(self._content)
        else:
            self._clear_indicators()
            self.account_label.show_greeting("")
            self._pages.setCurrentWidget(self.login_view)

    @Slot(str)
    def show_login_url(self, url: str) -> None:
        self.login_view.set_login_url(url)

    def show_config_needed(self, path: Path, error: str = "") -> None:
        self._account_state = "signed_out"
        self._clear_indicators()
        self._pages.setCurrentWidget(self.login_view)
        self.login_view.show_config_needed(path, error)

    def show_login_message(self, text: str) -> None:
        self.login_view.set_message(text)

    def add_history(self, time_text: str, text: str) -> None:
        # 계속 켜 두어도 목록이 무한히 커지지 않도록 가장 오래된 줄을 뺀다.
        self.history_list.insertItem(0, f"{time_text}  {text}")
        if self.history_list.count() > 100:
            self.history_list.takeItem(100)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._close_to_tray:
            # 다시 열 수 있는 트레이가 없으면 창을 닫아 프로그램을 끝낸다.
            super().closeEvent(event)
            return
        event.ignore()
        # 저장된 로그인을 복원하거나 연결을 재시도할 때는 창을 닫아도 계속 기다린다.
        if self._account_state not in ("signed_in", "restoring", "offline"):
            self.quit_requested.emit()
            return
        self.hide()
        self.hidden_to_tray.emit()

    def show_and_raise(self) -> None:
        # 최소화만 풀어 이전에 최대화했던 상태는 유지한다.
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
