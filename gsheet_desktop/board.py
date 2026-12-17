from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


STATUS_IN_USE = "사용 중"
STATUS_FREE = "사용 가능"
KST = timezone(timedelta(hours=9))
START_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class Server:
    # 빈 줄을 건너뛴 화면 순서와 실제 시트 줄 번호는 다를 수 있다.
    row: int
    name: str
    status: str
    user: str
    started: str
    reason: str


@dataclass(frozen=True)
class Snapshot:
    # 표와 내 카드가 항상 같은 시점의 값을 쓰도록 한 묶음으로 전달한다.
    servers: tuple[Server, ...]
    my_name: str
    fetched_at: datetime


def parse_board(rows: list[list[str]]) -> tuple[Server, ...]:
    servers = []
    for number, row in enumerate(rows, start=2):
        if not row or not row[0].strip():
            continue
        # 구글은 줄 끝의 빈칸을 잘라 보내므로 A~E 다섯 칸을 맞춰 준다.
        cells = [cell.strip() for cell in row[:5]]
        cells.extend([""] * (5 - len(cells)))
        servers.append(Server(number, *cells))
    return tuple(servers)


def find_rows(servers: tuple[Server, ...], name: str) -> tuple[Server, ...]:
    # 같은 이름이 여러 줄이면 어느 줄도 안전하게 고를 수 없어 전부 돌려준다.
    return tuple(server for server in servers if server.name == name)


def parse_roster(rows: list[list[str]]) -> dict[str, str]:
    roster = {}
    for row in rows:
        if len(row) < 2:
            continue
        email, name = row[0].strip().lower(), row[1].strip()
        if email and name:
            # 이메일이 중복되면 시트에서 먼저 나온 이름을 유지한다.
            roster.setdefault(email, name)
    return roster


def resolve_name(email: str, roster: dict[str, str]) -> str:
    # 명단에 없으면 기존 Apps Script처럼 이메일의 앞부분을 쓴다.
    email = email.strip()
    return roster.get(email.lower(), email.partition("@")[0])


def is_mine(server: Server, my_name: str) -> bool:
    # 사용 완료 후 이름만 남은 줄이나 모르는 상태는 내 카드에 올리지 않는다.
    return server.status == STATUS_IN_USE and server.user.strip() == my_name.strip()


def my_servers(snapshot: Snapshot) -> tuple[Server, ...]:
    return tuple(server for server in snapshot.servers if is_mine(server, snapshot.my_name))


def now_kst() -> datetime:
    # 시트의 시각은 GMT+9이고 시간대 표기가 없다. 비교하는 두 값의 형태를 맞춘다.
    return datetime.now(KST).replace(tzinfo=None)


def started_text(now: datetime) -> str:
    return now.strftime(START_FORMAT)


def _start_time(started: str) -> datetime | None:
    # strptime은 한 자리 월·일도 허용하므로 고정 자릿수인지 먼저 확인한다.
    if len(started) != 19:
        return None
    try:
        return datetime.strptime(started, START_FORMAT)
    except ValueError:
        return None


def elapsed_seconds(started: str, now: datetime) -> int | None:
    start = _start_time(started)
    if start is None or start > now:
        return None
    return int((now - start).total_seconds())


def elapsed_text(started: str, now: datetime) -> str | None:
    seconds = elapsed_seconds(started, now)
    if seconds is None:
        return None
    hours, minutes = divmod(seconds // 60, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}일 {hours}시간째"
    if hours:
        return f"{hours}시간 {minutes}분째"
    return f"{minutes}분째"


def started_clock(started: str) -> str | None:
    start = _start_time(started)
    return start.strftime("%H:%M") if start else None


def build_snapshot(board_rows: list[list[str]], roster_rows: list[list[str]],
                   email: str, now: datetime) -> Snapshot:
    return Snapshot(parse_board(board_rows), resolve_name(email, parse_roster(roster_rows)), now)
