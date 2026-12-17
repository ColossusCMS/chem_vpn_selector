import sys

from PySide6.QtWidgets import QApplication

from gsheet_desktop.ui.main_window import MainWindow


def main() -> int:
    # QApplication은 모든 창의 입력과 화면 갱신을 관리하므로 창보다 먼저 하나만 만든다.
    app = QApplication(sys.argv)
    app.setApplicationName("gsheet-desktop")

    # 창을 변수에 보관하지 않으면 Python이 객체를 정리해 창이 바로 사라질 수 있다.
    window = MainWindow()
    window.show()

    # 이벤트 루프는 tkinter의 mainloop()처럼 클릭이나 창 닫기 등의 이벤트를 기다리고
    # 처리한다. 마지막 창이 닫히면 루프가 끝나고 종료 코드를 시작점에 돌려준다.
    return app.exec()
