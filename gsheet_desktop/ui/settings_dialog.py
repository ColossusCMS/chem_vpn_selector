from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout,
)

from gsheet_desktop.settings import POLL_RANGE, USAGE_MAX, Settings


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, autostart_on: bool, autostart_available: bool,
                 account_text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("설정")
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        self.account_label = QLabel()
        self.account_label.setTextFormat(Qt.PlainText)
        self.account_label.setText(account_text)
        self.account_label.setWordWrap(True)
        layout.addWidget(self.account_label)

        fields = QGridLayout()
        fields.setColumnStretch(0, 1)
        fields.setVerticalSpacing(12)
        self.poll_spin = QSpinBox()
        self.poll_spin.setRange(*POLL_RANGE)
        self.poll_spin.setSuffix(" 초")
        self.poll_spin.setValue(settings.poll_seconds)
        poll_label = QLabel("조회 주기")
        poll_label.setBuddy(self.poll_spin)
        fields.addWidget(poll_label, 0, 0)
        fields.addWidget(self.poll_spin, 0, 1)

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
            spin.setMinimumSize(126, 30)
        fields.addWidget(self.usage_check, 1, 0)
        fields.addWidget(self.usage_spin, 1, 1)
        layout.addLayout(fields)

        self.autostart_check = QCheckBox("PC를 켤 때 자동 실행")
        self.autostart_check.setEnabled(autostart_available)
        self.autostart_check.setChecked(autostart_available and autostart_on)
        self.autostart_note = QLabel("실행 파일(exe·app)로 실행할 때만 설정할 수 있습니다")
        self.autostart_note.setWordWrap(True)
        self.autostart_note.setHidden(autostart_available)
        auto = QVBoxLayout()
        auto.setSpacing(6)
        auto.addWidget(self.autostart_check)
        auto.addWidget(self.autostart_note)
        layout.addLayout(auto)

        # 대화 상자는 저장과 취소를 결과로 돌려준다. 실제 설정은 저장한 경우에만 적용한다.
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.save_button = QPushButton("저장")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton("취소")
        self.cancel_button.clicked.connect(self.reject)
        for button in (self.save_button, self.cancel_button):
            button.setMinimumSize(84, 30)
            buttons.addWidget(button)
        layout.addLayout(buttons)

    def values(self) -> tuple[Settings, bool]:
        hours = self.usage_spin.value() if self.usage_check.isChecked() else 0
        return Settings(self.poll_spin.value(), hours), self.autostart_check.isChecked()
