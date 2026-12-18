from collections import defaultdict, deque
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QCloseEvent, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMainWindow,
    QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from gsheet_desktop.alerts import Alert, reservation_queues, waiting_servers
from gsheet_desktop.board import (
    STATUS_FREE, STATUS_IN_USE, Server, Snapshot, elapsed_text, is_mine,
    my_servers, started_clock,
)
from gsheet_desktop.ui.login_view import LoginView


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    font = label.font()
    font.setBold(True)
    font.setPointSizeF(font.pointSizeF() * 1.18)
    label.setFont(font)
    return label


class _ServerCard(QFrame):
    reason_requested = Signal(str, str)
    finish_requested = Signal(str)

    def __init__(self, server: Server):
        super().__init__()
        self.server = server
        self._busy = False
        self.setObjectName("serverCard")
        self.setStyleSheet(
            "QFrame#serverCard { background: palette(base); border: 1px solid palette(mid);"
            " border-left: 4px solid palette(highlight); border-radius: 6px; }"
        )
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 9, 16, 9)
        layout.setSpacing(4)
        title = QHBoxLayout()
        title.addWidget(_heading(server.name), 1)
        self.finish_button = QPushButton("사용 완료")
        self.finish_button.clicked.connect(self._finish)
        title.addWidget(self.finish_button)
        layout.addLayout(title)
        self.time_label = QLabel()
        self.time_label.setTextFormat(Qt.PlainText)
        layout.addWidget(self.time_label)
        self.queue_label = QLabel("대기 없음")
        layout.addWidget(self.queue_label)

        reason = QHBoxLayout()
        reason.addWidget(QLabel("이유:"))
        self.reason_edit = QLineEdit()
        self.reason_edit.setMaxLength(200)
        self.reason_edit.setText(server.reason)
        self.save_button = QPushButton("저장")
        reason.addWidget(self.reason_edit, 1)
        reason.addWidget(self.save_button)
        layout.addLayout(reason)
        self.reason_edit.textChanged.connect(self._update_save)
        self.reason_edit.returnPressed.connect(self._save)
        self.save_button.clicked.connect(self._save)
        self._update_save()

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
        elapsed = elapsed_text(self.server.started, now)
        if elapsed is None:
            self.time_label.setText(f"시작: {self.server.started}")
        else:
            self.time_label.setText(f"{started_clock(self.server.started)}부터 {elapsed}")


class MainWindow(QMainWindow):
    hidden_to_tray = Signal()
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
        self._email = ""
        self._close_to_tray = close_to_tray
        self.setWindowTitle("서버 현황")
        # 처음 크기만 정해 두면 사용자가 나중에 자유롭게 창 크기를 바꿀 수 있다.
        self.resize(900, 600)

        # QStackedWidget은 여러 화면을 겹쳐 두고 한 번에 하나만 보여 준다.
        # 로그인 화면을 먼저 넣어 계정 확인 전에는 본문이 잠깐이라도 보이지 않게 한다.
        self._pages = QStackedWidget()
        self.setCentralWidget(self._pages)
        self.login_view = LoginView()
        self._pages.addWidget(self.login_view)
        self.login_view.login_requested.connect(self.login_requested)
        self.login_view.cancel_requested.connect(self.login_cancel_requested)
        self.login_view.retry_requested.connect(self.login_retry_requested)

        self._content = QWidget()
        self._pages.addWidget(self._content)
        self._build_board()

    def _build_board(self) -> None:
        layout = QVBoxLayout(self._content)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(10)

        # 운영체제의 밝은 테마와 어두운 테마에서 모두 읽을 수 있게 강조색만 정한다.
        dark = self.palette().window().color().lightness() < 128
        self._free_color = QColor("#62D6B2" if dark else "#00694F")
        self._busy_color = QColor("#91BDFF" if dark else "#1759A6")
        account = QHBoxLayout()
        self.account_label = QLabel()
        self.account_label.setTextFormat(Qt.PlainText)
        self.account_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.last_fetch_label = QLabel()
        self.refresh_button = QPushButton("새로 고침")
        self.refresh_button.clicked.connect(self.refresh_requested)
        self.settings_button = QPushButton("설정")
        self.settings_button.clicked.connect(self.settings_requested)
        self.logout_button = QPushButton("로그아웃")
        self.logout_button.clicked.connect(self.logout_requested)
        account.addWidget(self.account_label, 1)
        account.addWidget(self.last_fetch_label)
        account.addSpacing(8)
        for button in (self.refresh_button, self.settings_button, self.logout_button):
            button.setMinimumSize(90, 30)
            account.addWidget(button)
        layout.addLayout(account)

        self.connection_label = QLabel()
        self.connection_label.setTextFormat(Qt.PlainText)
        self.connection_label.setWordWrap(True)
        self.connection_label.setStyleSheet(
            "background: #493415; color: #FFE0A3; padding: 8px; border-radius: 5px;"
            if dark else "background: #FFF1D6; color: #743A00; padding: 8px; border-radius: 5px;"
        )
        layout.addWidget(self.connection_label)

        layout.addWidget(_heading("내가 사용 중인 서버"))
        self.my_empty_label = QLabel("사용 중인 서버가 없습니다")
        layout.addWidget(self.my_empty_label)
        # 카드가 많아져도 표를 아래로 밀지 않도록 가로 스크롤 영역에 모은다.
        self._card_area = QScrollArea()
        self._card_area.setFrameShape(QFrame.NoFrame)
        self._card_area.setWidgetResizable(True)
        self._card_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        strip = QWidget()
        self._cards_layout = QHBoxLayout(strip)
        self._cards_layout.setContentsMargins(0, 0, 0, 0)
        self._cards_layout.setSpacing(12)
        self._cards_layout.setAlignment(Qt.AlignLeft)
        self._card_area.setWidget(strip)
        self._cards: list[_ServerCard] = []
        layout.addWidget(self._card_area)

        layout.addWidget(_heading("서버 현황"))
        # QTableWidget은 행과 열마다 QTableWidgetItem을 넣는 표다.
        # 시트와 내용이 달라지지 않도록 셀 편집을 막고 한 줄씩만 선택하게 한다.
        table = self.server_table = QTableWidget(0, 7)
        table.setHorizontalHeaderLabels(["서버", "상태", "사용자", "시작 시각", "이유", "예약", "동작"])
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(32)
        header = table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        table.setColumnWidth(5, 80)
        table.setColumnWidth(6, 190)
        for column, width in enumerate((112, 82, 86, 160)):
            table.setColumnWidth(column, width)
        layout.addWidget(table, 4)

        layout.addWidget(_heading("알림"))
        self.history_list = QListWidget()
        self.history_list.setMinimumHeight(58)
        layout.addWidget(self.history_list, 1)

        # 조회가 실패한 동안에도 마지막으로 확인한 카드의 경과 시간은 계속 흐른다.
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(30_000)
        self._elapsed_timer.timeout.connect(self.refresh_elapsed)
        self.clear_board()

    def show_snapshot(self, snapshot: Snapshot) -> None:
        self.account_label.setText(f"로그인됨: {snapshot.my_name} ({self._email})")
        self.account_label.setToolTip(self.account_label.text())
        self.last_fetch_label.setText(f"마지막 조회 {snapshot.fetched_at:%H:%M:%S}")
        self.connection_label.hide()
        self._show_cards(my_servers(snapshot))
        queues = reservation_queues(snapshot.alerts)
        for card in self._cards:
            count = len(queues.get(card.server.name, ()))
            card.queue_label.setText(f"대기 {count}명" if count else "대기 없음")
        self._show_rows(snapshot, queues)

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
                if column == 1 and text == STATUS_FREE:
                    item.setForeground(self._free_color)
                elif column == 1 and text == STATUS_IN_USE:
                    item.setForeground(self._busy_color)
                table.setItem(row, column, item)
            self._show_action(row, server, snapshot.my_name, server.name in waiting, position is not None)
            if server.name == name:
                table.selectRow(row)
                name = None
        # selectRow는 선택한 줄로 스크롤할 수 있어 마지막에 위치를 복원한다.
        table.verticalScrollBar().setValue(top)
        table.horizontalScrollBar().setValue(left)

    def action_button(self, row: int) -> QPushButton | None:
        cell = self.server_table.cellWidget(row, 6)
        return cell.findChild(QPushButton, "action") if cell else None

    def reserve_button(self, row: int) -> QPushButton | None:
        cell = self.server_table.cellWidget(row, 6)
        return cell.findChild(QPushButton, "reserve") if cell else None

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
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        for role, label, signal in buttons:
            button = QPushButton(label)
            button.setObjectName(role)
            # 포커스를 가진 버튼이 비활성화되면 Qt가 다음 줄로 선택을 옮긴다.
            button.setFocusPolicy(Qt.NoFocus)
            button.setAutoFillBackground(True)
            button.setEnabled(label != "응답 대기 중")
            button.clicked.connect(self._select_action_row)
            # 두 버튼이 반복문의 마지막 신호를 공유하지 않도록 각각 기억한다.
            button.clicked.connect(lambda checked=False, emit=signal.emit, name=server.name: emit(name))
            layout.addWidget(button)
        cell.setEnabled(not self._busy)
        self.server_table.setCellWidget(row, 6, cell)

    @Slot()
    def _select_action_row(self) -> None:
        # 버튼은 동작 칸 안에 들어 있으므로 칸의 현재 위치로 줄을 찾는다.
        cell = self.sender().parentWidget()
        row = self.server_table.rowAt(cell.geometry().center().y())
        if row >= 0:
            self.server_table.selectRow(row)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        for row in range(self.server_table.rowCount()):
            cell = self.server_table.cellWidget(row, 6)
            if cell is not None:
                # 칸 전체를 잠그면 다시 풀 때 응답 대기 중인 버튼은 계속 비활성 상태다.
                cell.setEnabled(not busy)
        for card in self._cards:
            card.set_busy(busy)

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
                card = _ServerCard(server)
                card.finish_requested.connect(self.finish_requested)
                card.reason_requested.connect(self.reason_requested)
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
        self._card_area.setVisible(bool(servers))
        if servers:
            self.refresh_elapsed()
            height = self._cards[0].sizeHint().height()
            self._card_area.setFixedHeight(height + self._card_area.horizontalScrollBar().sizeHint().height())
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
        # 연결이 끊겨도 직전 표와 마지막 성공 시각은 판단에 필요하므로 남겨 둔다.
        self.connection_label.setText(f"연결 끊김: {message}")
        self.connection_label.show()

    def clear_board(self) -> None:
        self.server_table.setRowCount(0)
        self._show_cards(())
        self.connection_label.clear()
        self.connection_label.hide()
        self.last_fetch_label.setText("조회 중…")
        self.account_label.setToolTip("")

    def show_account_state(self, state: str, email: str | None) -> None:
        # 본문으로 전환할 때도 로그인 화면이 이전 시도의 주소를 버리도록 알린다.
        self._email = email or ""
        self.login_view.set_state(state)
        if state == "signed_in":
            self.account_label.setText(f"로그인됨: {email}")
            self._pages.setCurrentWidget(self._content)
        else:
            self.account_label.clear()
            self._pages.setCurrentWidget(self.login_view)

    @Slot(str)
    def show_login_url(self, url: str) -> None:
        self.login_view.set_login_url(url)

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
        self.hide()
        self.hidden_to_tray.emit()

    def show_and_raise(self) -> None:
        # 최소화만 풀어 이전에 최대화했던 상태는 유지한다.
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
