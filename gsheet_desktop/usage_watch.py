from datetime import datetime

from gsheet_desktop.board import Snapshot, elapsed_seconds, my_servers


class UsageWatch:
    def __init__(self, interval_hours: int = 2):
        self._interval = interval_hours
        self._previous: dict[str, None] = {}
        self._expected: set[str] = set()
        self._steps: dict[tuple[str, str], int] = {}

    def set_interval(self, hours: int) -> None:
        if self._interval != hours:
            self._interval = hours
            # 간격이 바뀌면 지난 단계와 비교할 수 없다. 사용 표시의 변경 기록은 유지한다.
            self._steps.clear()

    def expect_release(self, name: str) -> None:
        self._expected.add(name)

    def cancel_expected(self, name: str) -> None:
        self._expected.discard(name)

    def reset(self) -> None:
        self._previous.clear()
        self._expected.clear()
        self._steps.clear()

    def check(self, snapshot: Snapshot, now: datetime) -> list[str]:
        mine = my_servers(snapshot)
        # 이름을 한 번씩만 기억하되 사라진 줄도 직전 시트 순서로 알릴 수 있게 한다.
        current = dict.fromkeys(server.name for server in mine)
        changed = self._previous.keys() - current.keys() - self._expected
        # 완료 전에 읽어 둔 조회 결과가 늦게 와도 실제로 내 표시가 사라질 때까지 기다린다.
        self._expected.intersection_update(current)
        messages = []
        for server in snapshot.servers:
            if server.name in changed:
                changed.remove(server.name)
                status = server.status or "빈칸"
                user = server.user or "빈칸"
                messages.append(f"{server.name}: 내 사용 표시가 바뀌었습니다 (지금: {status}, {user})")
        for name in self._previous:
            if name in changed:
                messages.append(f"{name}: 내 사용 표시가 바뀌었습니다 (시트에서 줄이 없어졌습니다)")
        self._previous = current
        if self._interval == 0:
            return messages

        # 같은 서버를 다시 쓰면 시작 시각이 달라진다. 첫 조회에는 지난 알림을 몰아 보내지 않는다.
        steps = {}
        for server in mine:
            seconds = elapsed_seconds(server.started, now)
            if seconds is None:
                continue
            key = (server.name, server.started)
            step = seconds // (3600 * self._interval)
            previous = self._steps.get(key, step)
            if step > previous and key not in steps:
                messages.append(f"{server.name}: 사용한 지 {step * self._interval}시간이 지났습니다")
            steps[key] = max(previous, step)
        self._steps = steps
        return messages
