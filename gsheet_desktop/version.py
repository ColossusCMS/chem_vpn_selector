import re
from dataclasses import dataclass
from enum import Enum, auto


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
        if not value or parse_version(value) is None:
            return cls(VersionStatus.FAILED)
        if is_newer(value, current):
            return cls(VersionStatus.NEW, value.strip().lstrip("vV"))
        return cls(VersionStatus.CURRENT)


def parse_version(text: str) -> tuple[int, ...] | None:
    text = text.strip()
    if not re.fullmatch(r"[vV]?[0-9]+(?:\.[0-9]+)*", text):
        return None
    try:
        return tuple(int(part) for part in text.lstrip("vV").split("."))
    except ValueError:
        # 지나치게 긴 숫자는 Python이 정수 변환을 거부할 수 있다.
        return None


def is_newer(latest: str, current: str) -> bool:
    left, right = parse_version(latest), parse_version(current)
    if left is None or right is None:
        return False
    # 1.0과 1.0.0은 같은 버전이다. 문자열 비교로는 1.10과 1.9의 순서도 뒤바뀐다.
    size = max(len(left), len(right))
    return left + (0,) * (size - len(left)) > right + (0,) * (size - len(right))


def latest_from_rows(rows: list[list[str]]) -> str | None:
    for row in rows:
        if row and "".join(row[0].split()) == "현재버전":
            # 구글은 끝의 빈 칸을 생략한다. 첫 항목이 비었어도 다음 동명 항목을 쓰지 않는다.
            value = row[1].strip() if len(row) > 1 else ""
            return value or None
    return None
