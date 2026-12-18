from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from gsheet_desktop import RELEASES_URL, __version__
from gsheet_desktop.ui import theme


def update_message(version: str) -> str:
    return f"새 버전 {version}이 있습니다."


class UpdateDialog(QDialog):
    def __init__(self, version: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("새 버전 안내")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*theme.UPDATE_MARGINS)
        layout.setSpacing(theme.GAP)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setObjectName("heading")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.current_label = QLabel(f"현재 버전 {__version__}")
        self.current_label.setObjectName("secondary")
        layout.addWidget(self.current_label)
        layout.addSpacing(theme.GAP)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.download_button = QPushButton("다운로드 페이지 열기")
        self.download_button.setProperty("variant", "primary")
        self.download_button.clicked.connect(self._open_releases)
        self.close_button = QPushButton("닫기")
        self.close_button.clicked.connect(self.reject)
        for button in (self.download_button, self.close_button):
            button.setMinimumSize(*theme.DIALOG_SIZE)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.ensurePolished()
        self.set_version(version)

    def set_version(self, version: str) -> None:
        self.message.setText(update_message(version))
        self.setFixedSize(theme.UPDATE_WIDTH, self.layout().totalHeightForWidth(theme.UPDATE_WIDTH))

    def _open_releases(self) -> None:
        # 시트에서는 버전만 가져온다. 브라우저로 열 수 있는 주소는 앱에 정해 둔다.
        QDesktopServices.openUrl(QUrl(RELEASES_URL))
        self.accept()
