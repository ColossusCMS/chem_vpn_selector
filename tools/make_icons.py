import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication


# 도구를 파일 경로로 실행해도 프로젝트에서 쓰는 트레이 그림을 그대로 불러온다.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gsheet_desktop.ui.tray import ICON_SIZES, draw_icon


def make_ico(draw=draw_icon) -> bytes:
    # Qt의 save는 한 장만 쓰므로 크기별 투명 PNG를 ICO의 목차 뒤에 모은다.
    header = struct.pack("<HHH", 0, 1, len(ICON_SIZES))
    entry = struct.Struct("<BBBBHHII")
    offset = len(header) + entry.size * len(ICON_SIZES)
    directory = bytearray()
    images = bytearray()
    for size in ICON_SIZES:
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not draw(size).save(buffer, "PNG"):
            raise OSError(f"{size}px 아이콘을 만들지 못했습니다.")
        data = bytes(buffer.data())
        # ICO의 폭과 높이는 한 바이트이고 0이 256px을 뜻한다.
        side = 0 if size == 256 else size
        directory.extend(entry.pack(side, side, 0, 0, 1, 32, len(data), offset))
        images.extend(data)
        offset += len(data)
    return header + directory + images


def main() -> None:
    # QPixmap을 사용하기 전에 Qt를 준비한다.
    app = QApplication(sys.argv)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    png, ico = assets / "icon.png", assets / "icon.ico"
    if not draw_icon(1024).save(str(png)):
        raise OSError(f"아이콘을 저장하지 못했습니다. {png}")
    ico.write_bytes(make_ico())
    print(png, ico, sep="\n")


if __name__ == "__main__":
    main()
