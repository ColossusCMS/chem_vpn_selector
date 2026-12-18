param(
    [string]$Uv = "uv"
)

$ErrorActionPreference = "Stop"

# PowerShell 5.1은 외부 명령의 실패를 자동으로 예외 처리하지 않는다.
function Invoke-ProjectUv {
    & $Uv @args
    if ($LASTEXITCODE -ne 0) {
        throw "uv 실행 실패 (종료 코드 $LASTEXITCODE)"
    }
}

function Assert-NoConfigFile {
    param([string]$Folder)
    if ((Test-Path -LiteralPath $Folder) -and
        (Get-ChildItem -LiteralPath $Folder -Recurse -Force -Filter config.json)) {
        throw "빌드 폴더의 config.json을 다른 곳으로 옮긴 뒤 다시 실행해 주세요. 빌드가 끝나면 gsheet-desktop.exe 옆에 다시 두세요."
    }
}

# 호출한 폴더와 무관하게 같은 프로젝트를 빌드하고 작업 후 원래 폴더로 돌아간다.
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $dist = "build/dist/gsheet-desktop"
    # PyInstaller가 이전 결과를 지우기 전에 사용자가 옆에 둔 설정도 보호한다.
    Assert-NoConfigFile $dist

    # 프로젝트의 Python 환경을 맞추고 테스트가 통과한 코드만 묶는다.
    Invoke-ProjectUv sync
    Invoke-ProjectUv run python -m unittest discover -s tests -v

    # 파일 이름과 설정 창이 같은 버전을 표시하도록 프로그램에서 읽는다.
    $version = Invoke-ProjectUv run python -c "import gsheet_desktop; print(gsheet_desktop.__version__)"
    $icon = Join-Path (Get-Location) "assets/icon.ico"
    Invoke-ProjectUv run pyinstaller --noconfirm --windowed --name gsheet-desktop --icon $icon `
        --distpath build/dist --workpath build/work --specpath build run.py

    # 탭 이름과 로그인 정보가 든 개인 설정은 배포 파일에 넣지 않는다.
    Assert-NoConfigFile $dist
    New-Item -ItemType Directory -Force -Path "build/release" | Out-Null
    $zip = "build/release/gsheet-desktop-$version-windows.zip"
    # 상위 폴더째 압축해 exe와 함께 필요한 파일들의 위치를 유지한다.
    Invoke-ProjectUv run python -m zipfile -c $zip $dist
    $result = Get-Item -LiteralPath $zip
    Write-Output ("{0} ({1:N0} bytes)" -f $result.FullName, $result.Length)
}
finally {
    Pop-Location
}
