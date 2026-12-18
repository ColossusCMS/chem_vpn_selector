from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from gsheet_desktop.alerts import TIME_FORMAT, Alert, parse_alerts, parse_time


STATUS_IN_USE = "사용 중"
STATUS_FREE = "사용 가능"
KST = timezone(timedelta(hours=9))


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
    alerts: tuple[Alert, ...] = ()
    # 시트에는 이메일 앞부분을 대신 써도, 인사말은 명단에서 찾은 이름만 쓴다.
    name_from_roster: bool = True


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
    return now.strftime(TIME_FORMAT)


def elapsed_seconds(started: str, now: datetime) -> int | None:
    start = parse_time(started)
    if start is None or start > now:
        return None
    return int((now - start).total_seconds())


def elapsed_text(started: str, now: datetime) -> str | None:
    seconds = elapsed_seconds(started, now)
    return _format_elapsed(seconds) if seconds is not None else None


def _format_elapsed(seconds: int) -> str:
    hours, minutes = divmod(seconds // 60, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}일 {hours}시간째"
    if hours:
        return f"{hours}시간 {minutes}분째"
    return f"{minutes}분째"


def started_clock(started: str) -> str | None:
    start = parse_time(started)
    return start.strftime("%H:%M") if start else None


def started_label(started: str, now: datetime) -> str | None:
    # 조회 시각이 아닌 화면 시계로 비교해야 새 조회 없이도 자정에 날짜가 붙는다.
    start = parse_time(started)
    if start is None or start > now:
        return None
    if start.year != now.year:
        pattern = "%Y-%m-%d %H:%M"
    elif start.date() != now.date():
        pattern = "%m-%d %H:%M"
    else:
        pattern = "%H:%M"
    elapsed = _format_elapsed(int((now - start).total_seconds()))
    return f"{start.strftime(pattern)}부터 · {elapsed}"


def build_snapshot(board_rows: list[list[str]], roster_rows: list[list[str]],
                   email: str, now: datetime, alert_rows=()) -> Snapshot:
    roster = parse_roster(roster_rows)
    return Snapshot(parse_board(board_rows), resolve_name(email, roster), now,
                    parse_alerts(alert_rows), name_from_roster=email.strip().lower() in roster)
