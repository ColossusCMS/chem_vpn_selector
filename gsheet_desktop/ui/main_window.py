import platform

from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QLabel, QMainWindow, QVBoxLayout, QWidget


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("서버 현황")
        # 처음 크기만 정해 두면 사용자가 나중에 자유롭게 창 크기를 바꿀 수 있다.
        self.resize(900, 600)

        # QMainWindow는 메뉴와 도구 모음 등의 자리를 따로 관리한다.
        # 본문은 가운데 영역에 QWidget 하나를 두고 그 안에 세로로 배치한다.
        content = QWidget()
        self.setCentralWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(40, 40, 40, 40)

        # 운영체제의 기본 글꼴을 유지하면서 제목만 강조한다.
        title = QLabel("1단계: 빈 창 띄우기")
        font = title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.5)
        title.setFont(font)
        layout.addWidget(title)

        # 소스와 exe가 같은 환경에서 실행되는지 비교할 수 있게 실제 버전을 읽는다.
        self.status_label = QLabel(
            f"Python {platform.python_version()} · Qt {qVersion()} 에서 실행 중입니다."
        )
        layout.addWidget(self.status_label)
        # 남는 높이를 아래쪽에 모아 창을 키워도 두 줄 사이가 벌어지지 않게 한다.
        layout.addStretch()
