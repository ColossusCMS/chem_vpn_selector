import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    activated = Signal()

    def __init__(self, key: str):
        super().__init__()
        # 같은 PC 안에서만 쓰는 이름으로 먼저 켜진 프로그램에 연결해 본다.
        # 서버의 부모를 self로 두면 프로그램이 끝날 때 서버도 함께 정리된다.
        self._server = QLocalServer(self)
        client = QLocalSocket()
        client.connectToServer(key)
        if client.waitForConnected(500):
            if sys.platform == "win32":
                self._allow_activation(client)
            client.write(b"open\n")
            client.flush()
            client.disconnectFromServer()
            return

        # 강제 종료 뒤에 소켓 이름만 남을 수 있어 연결에 실패한 경우에만 지운다.
        QLocalServer.removeServer(key)
        self._server.newConnection.connect(self._accept)
        if not self._server.listen(key):
            raise RuntimeError(self._server.errorString())

    def is_primary(self) -> bool:
        return self._server.isListening()

    @staticmethod
    def _allow_activation(client: QLocalSocket) -> None:
        # Windows는 백그라운드 프로그램이 다른 앱의 입력을 빼앗지 못하게 한다.
        # 사용자가 방금 실행한 쪽에서 연결 상대에게만 창을 앞으로 가져올 권한을 준다.
        import ctypes

        pipe = ctypes.c_void_p(client.socketDescriptor())
        pid = ctypes.c_ulong()
        if ctypes.windll.kernel32.GetNamedPipeServerProcessId(pipe, ctypes.byref(pid)):
            ctypes.windll.user32.AllowSetForegroundWindow(pid)

    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            # 접속 직후에는 상대가 아직 창 활성화 권한을 넘기기 전일 수 있다.
            # 요청 한 줄을 보내고 연결을 닫은 시점에 한 번만 창을 연다.
            if client.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                client.deleteLater()
                self.activated.emit()
            else:
                client.disconnected.connect(self.activated)
                client.disconnected.connect(client.deleteLater)
