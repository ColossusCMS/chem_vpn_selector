import secrets
import string
from dataclasses import dataclass
from datetime import datetime


KIND_CHECK, KIND_CHECK_REPLY = "확인요청", "확인응답"
REPLY_STILL, REPLY_DONE = "계속 사용 중", "사용 종료"
CHECK_SECONDS = 300
KIND_RESERVE, KIND_CANCEL, KIND_TURN_REPLY, KIND_TIMEOUT = "예약", "예약취소", "차례응답", "시간초과"
TURN_USE, TURN_SKIP = "사용", "안 씀"
TURN_SECONDS, WATCH_SECONDS = 300, 330
_CLOSINGS = (KIND_CANCEL, KIND_TURN_REPLY, KIND_TIMEOUT)
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class Alert:
    time: str
    kind: str
    server: str
    sender: str
    receiver: str
    content: str
    id: str
    ref: str


def parse_alerts(rows: list[list[str]]) -> tuple[Alert, ...]:
    seen = set()
    alerts = []
    for row in rows:
        cells = [cell.strip() for cell in row[:8]]
        cells.extend([""] * (8 - len(cells)))
        alert = Alert(*cells)
        # 재시도로 같은 줄이 여러 번 남아도 처음 기록된 한 건으로 다룬다.
        if not alert.kind or not alert.id or alert.id in seen:
            continue
        seen.add(alert.id)
        alerts.append(alert)
    return tuple(alerts)


def new_id() -> str:
    return "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))


def alert_row(now: datetime, kind: str, server: str, sender: str, alert_id: str,
              receiver: str = "-", content: str = "-", ref: str = "-") -> list[str]:
    return [now.strftime(TIME_FORMAT), kind, server, sender, receiver, content, alert_id, ref]


def parse_time(text: str) -> datetime | None:
    # 현황과 알림이 같은 시각 형식을 쓴다. strptime이 한 자리 월·일도 허용해 길이를 먼저 본다.
    if len(text) != 19:
        return None
    try:
        return datetime.strptime(text, TIME_FORMAT)
    except ValueError:
        return None


def age_seconds(alert: Alert, now: datetime) -> float | None:
    sent = parse_time(alert.time)
    if sent is None:
        return None
    age = (now - sent).total_seconds()
    # 보낸 PC의 시계가 조금 빠르더라도 요청을 바로 볼 수 있도록 한다.
    return max(0, age) if age >= -60 else None


def reply_to(alerts: tuple[Alert, ...], alert_id: str) -> Alert | None:
    # 같은 서버에 여러 번 물을 수 있으므로 응답의 참조ID로 원래 요청을 찾는다.
    return next((a for a in alerts if a.kind == KIND_CHECK_REPLY and a.ref == alert_id), None)


def _pending(alerts: tuple[Alert, ...], now: datetime):
    # 응답이 있는 요청들을 한 번에 골라 두면 요청마다 모든 줄을 다시 훑지 않아도 된다.
    answered = {a.ref for a in alerts if a.kind == KIND_CHECK_REPLY}
    for alert in alerts:
        if alert.kind == KIND_CHECK and alert.id not in answered:
            age = age_seconds(alert, now)
            if age is not None and age < CHECK_SECONDS:
                yield alert


def incoming_checks(alerts, my_name: str, my_server_names: frozenset[str],
                    now: datetime) -> tuple[Alert, ...]:
    return tuple(a for a in _pending(alerts, now)
                 if a.receiver == my_name and a.server in my_server_names)


def waiting_servers(alerts, my_name: str, now: datetime) -> frozenset[str]:
    return frozenset(a.server for a in _pending(alerts, now) if a.sender == my_name)


def closing_of(alerts, reservation_id: str) -> Alert | None:
    return next((a for a in alerts if a.kind in _CLOSINGS and a.ref == reservation_id), None)


def reservation_queues(alerts: tuple[Alert, ...]) -> dict[str, tuple[Alert, ...]]:
    # 기존 줄을 고치지 않으므로 마감 줄이 참조하는 예약을 먼저 제외한다.
    # 집합에 같은 ID가 여러 번 들어와도 해당 예약 하나만 닫힌다.
    closed = {a.ref for a in alerts if a.kind in _CLOSINGS}
    queues: dict[str, dict[str, Alert]] = {}
    for alert in alerts:
        if alert.kind == KIND_RESERVE and alert.id not in closed:
            # 딕셔너리는 추가된 순서를 지킨다. 같은 사람은 가장 앞선 열린 예약만 센다.
            queues.setdefault(alert.server, {}).setdefault(alert.sender, alert)
    return {server: tuple(people.values()) for server, people in queues.items()}


def open_reservations(alerts: tuple[Alert, ...], server: str) -> tuple[Alert, ...]:
    return reservation_queues(alerts).get(server, ())


def my_reservation(alerts, server: str, name: str) -> Alert | None:
    return next((a for a in open_reservations(alerts, server) if a.sender == name), None)


def queue_position(alerts, server: str, name: str) -> int | None:
    queue = open_reservations(alerts, server)
    return next((i for i, a in enumerate(queue, 1) if a.sender == name), None)
