# PyInstaller는 시작점을 파일 경로로 받으므로 여기서도 같은 main()을 호출한다.
import sys

from gsheet_desktop.app import main

if __name__ == "__main__":
    sys.exit(main())
