# 프로그램 자체의 버전을 Python이나 Qt의 버전과 구분해 둔다.
__version__ = "1.0.0-beta.1"

# 화면 이름을 바꿔도 설정과 로그인에 쓰는 내부 이름 gsheet-desktop은 유지한다.
APP_TITLE = "VPN서버 접속 현황"
REPO_URL = "https://github.com/ColossusCMS/chem_vpn_selector"
RELEASES_URL = REPO_URL + "/releases"


def window_title() -> str:
    # 트레이와 OS 알림은 앱 이름만 쓰고 메인 창에만 실행 중인 버전을 표시한다.
    return f"{APP_TITLE} v{__version__}"
