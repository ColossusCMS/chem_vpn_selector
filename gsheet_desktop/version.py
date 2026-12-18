import re
from dataclasses import dataclass, field
from enum import Enum, auto


@dataclass(frozen=True, order=True)
class Version:
    # 숫자 부분이 같을 때만 출시 단계와 그 안의 번호를 차례로 비교한다.
    numbers: tuple[int, ...]
    stage: int
    serial: int
    display: str = field(compare=False)


_STAGES = {"alpha": 0, "beta": 1, "rc": 2, "": 3}
_VERSION = re.compile(
    r"v?(?P<numbers>[0-9]+(?:\.[0-9]+)*)(?:-(?P<stage>alpha|beta|rc)(?:\.(?P<serial>[0-9]+))?)?",
    re.IGNORECASE | re.ASCII,
)


def parse_version(text: str) -> Version | None:
    text = text.strip()
    match = _VERSION.fullmatch(text)
    if not match:
        return None
    try:
        numbers = [int(part) for part in match["numbers"].split(".")]
        serial = int(match["serial"] or 0)
    except ValueError:
        # 지나치게 긴 숫자는 Python이 정수 변환을 거부할 수 있다.
        return None
    # 1.0과 1.0.0을 같은 값으로 비교하되 화면에는 시트에 적힌 자릿수와 대소문자를 남긴다.
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    stage = _STAGES[(match["stage"] or "").lower()]
    return Version(tuple(numbers), stage, serial, text.lstrip("vV"))


class VersionStatus(Enum):
    NEW = auto()
    CURRENT = auto()
    FAILED = auto()


@dataclass(frozen=True)
class VersionResult:
    status: VersionStatus
    version: str = ""

    @classmethod
    def compare(cls, value: str | None, current: str) -> "VersionResult":
        # 비교할 수 없는 값까지 '최신'으로 안내하지 않도록 먼저 형식을 검사한다.
        latest, installed = parse_version(value or ""), parse_version(current)
        if latest is None or installed is None:
            return cls(VersionStatus.FAILED)
        if latest > installed:
            return cls(VersionStatus.NEW, latest.display)
        return cls(VersionStatus.CURRENT)


def is_newer(latest: str, current: str) -> bool:
    return VersionResult.compare(latest, current).status == VersionStatus.NEW


def latest_from_rows(rows: list[list[str]]) -> str | None:
    for row in rows:
        if row and "".join(row[0].split()) == "현재버전":
            # 구글은 끝의 빈 칸을 생략한다. 첫 항목이 비었어도 다음 동명 항목을 쓰지 않는다.
            value = row[1].strip() if len(row) > 1 else ""
            return value or None
    return None
