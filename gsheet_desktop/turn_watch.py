from dataclasses import dataclass
from datetime import datetime

from gsheet_desktop.alerts import (
    KIND_TIMEOUT, KIND_TURN_REPLY, TURN_SECONDS, TURN_SKIP, TURN_USE, WATCH_SECONDS,
    Alert, closing_of, reservation_queues,
)
from gsheet_desktop.board import STATUS_FREE, STATUS_IN_USE, Snapshot, find_rows, is_mine
from gsheet_desktop.ui.popup import PopupRequest


@dataclass(frozen=True)
class Closing:
    reservation: Alert
    kind: str
    content: str
    receiver: str


@dataclass(frozen=True)
class TurnEvents:
    ask: tuple[PopupRequest, ...] = ()
    cancel: tuple[str, ...] = ()
    info: tuple[str, ...] = ()
    close: tuple[Closing, ...] = ()


class TurnWatch:
    def __init__(self):
        self._open: dict[str, Alert] = {}
        self._answered: set[str] = set()
        self._mine: dict[str, Alert] = {}
        self._observed: dict[tuple[str, str], datetime] = {}
        self._last_check: datetime | None = None
        self._max_gap = 90
        self._last_close: dict[str, datetime] = {}
        self._expired: set[str] = set()

    def set_poll_seconds(self, seconds: float) -> None:
        # 조회 주기를 길게 설정한 사람도 정상적인 조회 사이에는 관찰을 이어 간다.
        self._max_gap = max(90, seconds * 3)

    def request(self, popup_id: str) -> Alert | None:
        return self._open.get(popup_id)

    def answered(self, popup_id: str) -> None:
        self._open.pop(popup_id, None)
        self._answered.add(popup_id)

    def expired(self, popup_id: str, now: datetime) -> None:
        # 본인이 만료 안내를 이미 받았으므로 다음 조회에서 같은 안내를 반복하지 않는다.
        self.answered(popup_id)
        self._expired.add(popup_id)
        self._last_close[popup_id] = now

    def reset(self) -> tuple[str, ...]:
        pending = tuple(self._open)
        self._open.clear()
        self._answered.clear()
        self._mine.clear()
        self._observed.clear()
        self._last_check = None
        self._last_close.clear()
        self._expired.clear()
        return pending

    def check(self, snapshot: Snapshot, now: datetime) -> TurnEvents:
        # 시트에는 서버가 빈 시각이 없다. 절전이나 연결 끊김으로 보지 못한 시간은
        # 다른 사람의 차례를 넘기는 근거로 쓰지 않는다.
        if self._last_check is not None and (now - self._last_check).total_seconds() > self._max_gap:
            self._observed.clear()
        self._last_check = now
        queues = reservation_queues(snapshot.alerts)
        active = {a.id for queue in queues.values() for a in queue}
        mine = {a.id: a for queue in queues.values() for a in queue if a.sender == snapshot.my_name}
        info = []
        for rid, previous in self._mine.items():
            if rid not in mine and rid not in self._expired:
                end = closing_of(snapshot.alerts, rid)
                if end and end.kind == KIND_TIMEOUT:
                    info.append(f"{previous.server}: 예약 차례가 지나갔습니다")
        self._mine = mine
        self._answered.intersection_update(mine)
        self._expired.intersection_update(mine)
        self._last_close = {key: t for key, t in self._last_close.items() if key in active}

        ask, close = [], []
        eligible = {}
        observed = {}
        for rid, reservation in mine.items():
            name = reservation.server
            rows = find_rows(snapshot.servers, name)
            if len(rows) != 1:
                continue
            server = rows[0]
            first = queues[name][0]
            if is_mine(server, snapshot.my_name):
                close.append(Closing(reservation, KIND_TURN_REPLY, TURN_USE, "-"))
            elif server.status == STATUS_IN_USE:
                if rid in self._open and first.id == rid:
                    info.append(f"{name}: 다른 사람이 먼저 사용을 시작했습니다. 예약은 유지됩니다.")
            elif server.status == STATUS_FREE:
                if first.id != rid:
                    # 매 조회 때 아직 조건이 맞는 관찰만 남긴다. 1번이 바뀌어도 새로 센다.
                    key = (name, first.id)
                    observed[key] = self._observed.get(key, now)
                    if (now - observed[key]).total_seconds() >= WATCH_SECONDS:
                        close.append(Closing(first, KIND_TIMEOUT, "-", first.sender))
                elif rid in self._expired:
                    close.append(Closing(reservation, KIND_TIMEOUT, "-", reservation.sender))
                elif rid not in self._answered:
                    eligible[rid] = reservation
                    if rid not in self._open:
                        ask.append(PopupRequest(
                            rid, "예약한 서버가 비었습니다", f"{name}: 지금 사용하시겠습니까?",
                            (TURN_USE, TURN_SKIP), TURN_SECONDS,
                        ))

        cancel = tuple(rid for rid in self._open if rid not in eligible)
        self._open = eligible
        self._observed = observed

        # 쓰기 결과가 다음 조회에 아직 안 보이더라도 같은 마감을 매번 요청하지 않는다.
        due = []
        for closing in close:
            rid = closing.reservation.id
            last = self._last_close.get(rid)
            if last is None or (now - last).total_seconds() >= 60:
                due.append(closing)
                self._last_close[rid] = now
        return TurnEvents(tuple(ask), cancel, tuple(info), tuple(due))
