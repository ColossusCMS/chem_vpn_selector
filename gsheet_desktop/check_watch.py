import math
from dataclasses import dataclass
from datetime import datetime

from gsheet_desktop.alerts import (
    CHECK_SECONDS, KIND_CHECK, REPLY_DONE, REPLY_STILL, Alert, age_seconds,
    incoming_checks, reply_to,
)
from gsheet_desktop.board import Snapshot, my_servers
from gsheet_desktop.ui.popup import PopupRequest


@dataclass(frozen=True)
class CheckEvents:
    ask: tuple[PopupRequest, ...] = ()
    cancel: tuple[str, ...] = ()
    info: tuple[str, ...] = ()


class CheckWatch:
    def __init__(self):
        self._first = True
        self._open: dict[str, Alert] = {}
        self._handled: set[str] = set()
        self._notified: set[str] = set()

    def request(self, alert_id: str) -> Alert | None:
        return self._open.get(alert_id)

    def answered(self, alert_id: str) -> None:
        # 응답을 기록하기 전에 조회가 한 번 더 와도 닫은 팝업을 다시 띄우지 않는다.
        self._open.pop(alert_id, None)
        self._handled.add(alert_id)

    def reset(self) -> tuple[str, ...]:
        pending = tuple(self._open)
        self._open.clear()
        self._handled.clear()
        self._notified.clear()
        self._first = True
        return pending

    def check(self, snapshot: Snapshot, now: datetime) -> CheckEvents:
        alerts = snapshot.alerts
        mine = frozenset(server.name for server in my_servers(snapshot))
        incoming = incoming_checks(alerts, snapshot.my_name, mine, now)
        active = {request.id for request in incoming}
        cancel = tuple(key for key in self._open if key not in active)
        for key in cancel:
            self.answered(key)

        # 시트에서 정리된 요청은 기억할 필요가 없다. 오래 켜 두어도 기록이 쌓이지 않는다.
        ids = {a.id for a in alerts if a.kind == KIND_CHECK}
        self._handled.intersection_update(ids)
        self._notified.intersection_update(ids)

        ask = []
        for request in incoming:
            if request.id in self._open or request.id in self._handled:
                continue
            self._open[request.id] = request
            # 팝업을 발견한 시각이 아니라 시트에 요청이 기록된 시각부터 5분을 센다.
            remaining = CHECK_SECONDS - age_seconds(request, now)
            ask.append(PopupRequest(
                request.id, f"{request.sender} 님의 확인 요청",
                f"{request.server}: 아직 사용 중이신가요?", (REPLY_STILL, REPLY_DONE),
                max(1, math.ceil(remaining)),
            ))

        info = []
        for request in alerts:
            if request.kind != KIND_CHECK or request.sender != snapshot.my_name:
                continue
            if request.id in self._notified:
                continue
            reply = reply_to(alerts, request.id)
            age = age_seconds(request, now)
            if reply is None and age is not None and age < CHECK_SECONDS:
                continue
            # 첫 조회에서 끝난 요청까지 알려 주면 재실행할 때마다 지난 알림이 쏟아진다.
            self._notified.add(request.id)
            if self._first or age is None:
                continue
            if reply is not None:
                info.append(f'{reply.sender} 님: {request.server} "{reply.content}"')
            else:
                info.append(f"{request.receiver} 님: {request.server} 확인 요청에 응답이 없습니다")
        self._first = False
        return CheckEvents(tuple(ask), cancel, tuple(info))
