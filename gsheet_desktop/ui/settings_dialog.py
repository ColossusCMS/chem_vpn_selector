from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QVBoxLayout,
)

from gsheet_desktop import RELEASES_URL, REPO_URL, __version__
from gsheet_desktop.settings import POLL_RANGE, USAGE_MAX, Settings
from gsheet_desktop.ui import theme
from gsheet_desktop.ui.icons import ActionButton
from gsheet_desktop.ui.update_dialog import update_message
from gsheet_desktop.version import VersionResult, VersionStatus


def _link(text: str, url: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("repoLink")
    button.setToolTip(url)
    button.setCursor(Qt.PointingHandCursor)
    # 링크에 Tab으로 이동한 뒤 Enter를 눌렀을 때 설정이 적용되지 않게 한다.
    button.setAutoDefault(True)
    button.setFocusPolicy(Qt.StrongFocus)
    button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
    return button


class SettingsDialog(QDialog):
    apply_requested = Signal(object, bool)
    check_requested = Signal()

    def __init__(self, settings: Settings, autostart_on: bool, autostart_available: bool,
                 account_text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("설정")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*theme.SETTINGS_MARGINS)
        layout.setSpacing(theme.SETTINGS_GAP)
        self.account_label = QLabel()
        self.account_label.setObjectName("settingsAccount")
        self.account_label.setTextFormat(Qt.PlainText)
        self.account_label.setText(account_text)
        self.account_label.setWordWrap(True)
        layout.addWidget(self.account_label)

        fields = QGridLayout()
        fields.setColumnStretch(0, 1)
        fields.setVerticalSpacing(theme.FIELD_GAP)
        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumSize(*theme.SPIN_SIZE)
        # 표시 이름이 바뀌어도 저장해 둔 선택을 찾을 수 있도록 식별자를 따로 둔다.
        for choice in theme.THEMES:
            self.theme_combo.addItem(choice.name, choice.id)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(settings.theme)))
        theme_label = QLabel("테마")
        theme_label.setBuddy(self.theme_combo)
        fields.addWidget(theme_label, 0, 0)
        fields.addWidget(self.theme_combo, 0, 1)

        self.poll_spin = QSpinBox()
        self.poll_spin.setRange(*POLL_RANGE)
        self.poll_spin.setSuffix(" 초")
        self.poll_spin.setValue(settings.poll_seconds)
        poll_label = QLabel("조회 주기")
        poll_label.setBuddy(self.poll_spin)
        fields.addWidget(poll_label, 1, 0)
        fields.addWidget(self.poll_spin, 1, 1)

        self.usage_check = QCheckBox("사용 시간 알림")
        self.usage_check.setChecked(settings.usage_hours > 0)
        self.usage_spin = QSpinBox()
        self.usage_spin.setRange(1, USAGE_MAX)
        self.usage_spin.setSuffix(" 시간마다")
        # 0은 알림을 끈다는 뜻이다. 다시 켤 때 쓸 간격은 입력 칸에 남겨 둔다.
        self.usage_spin.setValue(settings.usage_hours or Settings().usage_hours)
        self.usage_spin.setEnabled(self.usage_check.isChecked())
        self.usage_check.toggled.connect(self.usage_spin.setEnabled)
        for spin in (self.poll_spin, self.usage_spin):
            spin.setMinimumSize(*theme.SPIN_SIZE)
        fields.addWidget(self.usage_check, 2, 0)
        fields.addWidget(self.usage_spin, 2, 1)

        self.autostart_check = QCheckBox("PC를 켤 때 자동 실행")
        theme.use_fusion(self.theme_combo, self.poll_spin, self.usage_spin,
                         self.usage_check, self.autostart_check)
        self.autostart_check.setEnabled(autostart_available)
        self.autostart_check.setChecked(autostart_available and autostart_on)
        self.autostart_note = QLabel("실행 파일(exe·app)로 실행할 때만 설정할 수 있습니다")
        self.autostart_note.setObjectName("secondary")
        self.autostart_note.setWordWrap(True)
        self.autostart_note.setHidden(autostart_available)
        auto = QVBoxLayout()
        auto.setSpacing(theme.TIGHT)
        auto.addWidget(self.autostart_check)
        auto.addWidget(self.autostart_note)
        fields.addLayout(auto, 3, 0, 1, 2)

        self.version_label = QLabel(f"버전 {__version__}")
        self.check_button = ActionButton("업데이트 확인")
        self.check_button.setMinimumSize(*theme.SPIN_SIZE)
        self.check_button.clicked.connect(self._request_check)
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(theme.SPIN_INTERVAL_MS)
        self._spin_timer.timeout.connect(self._advance_spin)
        self.finished.connect(self._spin_timer.stop)
        fields.addWidget(self.version_label, 4, 0)
        fields.addWidget(self.check_button, 4, 1)

        self.result_label = QLabel()
        self.result_label.setObjectName("secondary")
        self.result_label.setTextFormat(Qt.PlainText)
        self.update_link = _link("다운로드 페이지", RELEASES_URL)
        self.update_link.setProperty("download", True)
        # 빈 상태에서도 링크 한 줄의 높이를 확보해 조회 결과에 따라 창이 움직이지 않게 한다.
        policy = self.update_link.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.update_link.setSizePolicy(policy)
        self.update_link.hide()
        result = QHBoxLayout()
        result.setSpacing(theme.TIGHT)
        result.addWidget(self.result_label)
        result.addWidget(self.update_link)
        result.addStretch()
        group = QVBoxLayout()
        group.setSpacing(theme.TIGHT)
        group.addLayout(fields)
        group.addLayout(result)
        layout.addLayout(group)

        buttons = QHBoxLayout()
        buttons.setSpacing(theme.SETTINGS_GAP)
        self.repo_link = _link("GitHub 저장소", REPO_URL)
        buttons.addWidget(self.repo_link)
        buttons.addStretch()
        self.apply_button = QPushButton("적용")
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.setDefault(True)
        self.apply_button.clicked.connect(self._apply)
        self.close_button = QPushButton("닫기")
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        for button in (self.apply_button, self.close_button):
            button.setMinimumSize(*theme.DIALOG_SIZE)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        # 변경 횟수 대신 실제로 저장할 값을 비교하면 원래대로 되돌렸을 때도 맞는다.
        self._applied = self.values()
        self.apply_button.setEnabled(False)
        self.theme_combo.currentIndexChanged.connect(self._update_apply)
        self.poll_spin.valueChanged.connect(self._update_apply)
        self.usage_check.toggled.connect(self._update_apply)
        self.usage_spin.valueChanged.connect(self._update_apply)
        self.autostart_check.toggled.connect(self._update_apply)

        # 배율에 맞는 글꼴과 자동 실행 안내의 표시 여부가 정해진 뒤 줄바꿈까지 반영한다.
        self.ensurePolished()
        height = self.layout().totalHeightForWidth(theme.SETTINGS_WIDTH)
        self.setFixedSize(theme.SETTINGS_WIDTH, height)

    def _request_check(self) -> None:
        self.show_checking()
        self.check_requested.emit()

    def show_checking(self) -> None:
        self.check_button.setEnabled(False)
        self.check_button.angle = 0
        self._spin_timer.start()
        self._show_result("확인 중…")

    def _advance_spin(self) -> None:
        self.check_button.angle = (self.check_button.angle + theme.SPIN_STEP) % 360
        self.check_button.update()

    def show_version_result(self, result: VersionResult) -> None:
        self._spin_timer.stop()
        self.check_button.angle = None
        self.check_button.setEnabled(True)
        if result.status == VersionStatus.NEW:
            self._show_result(update_message(result.version), download=True)
        elif result.status == VersionStatus.CURRENT:
            self._show_result("최신 버전입니다.")
        else:
            self._show_result("버전 정보를 확인하지 못했습니다.")

    def _show_result(self, text: str, download: bool = False) -> None:
        self.result_label.setText(text)
        self.result_label.setObjectName("newVersion" if download else "secondary")
        self.result_label.style().polish(self.result_label)
        self.update_link.setVisible(download)

    def values(self) -> tuple[Settings, bool]:
        hours = self.usage_spin.value() if self.usage_check.isChecked() else 0
        settings = Settings(self.poll_spin.value(), hours, self.theme_combo.currentData())
        return settings, self.autostart_check.isChecked()

    def _update_apply(self) -> None:
        self.apply_button.setEnabled(self.values() != self._applied)

    def _apply(self) -> None:
        self.apply_requested.emit(*self.values())
        # 같은 화면 스레드에서 자동 실행 실패로 체크가 복원될 수 있어 처리 후 다시 읽는다.
        self._applied = self.values()
        self.apply_button.setEnabled(False)
