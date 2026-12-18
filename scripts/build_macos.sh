#!/bin/bash
set -euo pipefail

if [[ "$(uname -s)" != Darwin ]]; then
    echo "macOS에서 실행해 주세요." >&2
    exit 1
fi

# 어느 폴더에서 호출하더라도 프로젝트의 잠금 파일과 시작점을 사용한다.
cd "$(dirname "$0")/.."
app="build/dist/gsheet-desktop.app"

check_config() {
    if [[ -d "$1" ]]; then
        local found
        found=$(find "$1" -iname config.json -print -quit)
        if [[ -n "$found" ]]; then
            echo "빌드 폴더의 config.json을 다른 곳으로 옮긴 뒤 다시 실행해 주세요. 빌드가 끝나면 gsheet-desktop.app 옆에 다시 두세요." >&2
            exit 1
        fi
    fi
}

# 이전 결과에 보관한 설정이 있다면 PyInstaller가 지우기 전에 멈춘다.
check_config "$app"
check_config build/dist/gsheet-desktop

# 의존성을 맞추고 테스트에 통과한 코드만 묶는다.
uv sync
uv run python -m unittest discover -s tests -v
version=$(uv run python -c 'import gsheet_desktop; print(gsheet_desktop.__version__)')

# 일반 화면과 Retina 화면에 맞는 크기를 모두 담아 macOS 아이콘을 만든다.
icons=build/icon.iconset
mkdir -p "$icons" build/release
for size in 16 32 128 256 512; do
    double=$((size * 2))
    sips -z "$size" "$size" assets/icon.png --out "$icons/icon_${size}x${size}.png"
    sips -z "$double" "$double" assets/icon.png --out "$icons/icon_${size}x${size}@2x.png"
done
iconutil -c icns "$icons" -o build/icon.icns

# spec 파일 위치가 달라도 아이콘을 찾도록 절대 경로를 넘긴다.
uv run pyinstaller --noconfirm --windowed --name gsheet-desktop \
    --icon "$PWD/build/icon.icns" --osx-bundle-identifier kr.gsheet-desktop \
    --distpath build/dist --workpath build/work --specpath build run.py

# 설정 파일을 제외하고 빌드한 Mac의 아키텍처를 파일 이름에 표시한다.
check_config "$app"
dmg="build/release/gsheet-desktop-${version}-macos-$(uname -m).dmg"
hdiutil create -volname gsheet-desktop -srcfolder "$app" -ov -format UDZO "$dmg"
printf '%s (%s bytes)\n' "$PWD/$dmg" "$(stat -f %z "$dmg")"
