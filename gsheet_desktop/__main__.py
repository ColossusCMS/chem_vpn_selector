# python -m gsheet_desktop으로 실행하면 Python이 이 파일에서 시작한다.
import sys

from gsheet_desktop.app import main

if __name__ == "__main__":
    sys.exit(main())
