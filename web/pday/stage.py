"""근처 공연 찾기. LLM 없이 규칙으로 고른다. KOPIS는 공연마다 상세를 따로 물어야 해서
앞으로 7일 것을 하루 한 번 미리 받아 둔다."""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .deps import Deps
from .fmt import say_date
from .geo import Travel, estimate_travel, haversine_km
from .models import Performance, Point, Venue
from .schedule import times_on
from .search import Fix, Query, resolve_origin
from .when import TimeRange, hhmm, parse_day, parse_time, to_min

DAYS = 7
KEEP_DAYS = 2  # 새로 못 받으면 옛것을 쓰되 이틀이 지나면 쓰지 않는다
MAX_KM = 20
COUNT = 3
SPARE = 20  # 표를 받고 자리에 앉을 여유(분). 늦으면 못 들어가는 공연이 많아 영화(5분)보다 길다. 직접 정한 값
RETRY = 60 * 60
log = logging.getLogger("pday")

Fetch = Callable[[str, str, dict[str, Venue]], Awaitable[tuple[Performance, ...]]]


class Store:
    """받아 둔 공연. KOPIS의 데이터 보관 조건을 확인하지 못해 파일에 남기지 않고 메모리에만 둔다."""

    def __init__(self, fetch: Fetch, today: Callable[[], date] = date.today):
        self.fetch, self.today = fetch, today
        self.day: date | None = None  # 받은 날
        self.items: tuple[Performance, ...] = ()

    def get(self) -> tuple[Performance, ...] | None:
        """쓸 수 있는 공연 목록. 아직 못 받았거나 너무 오래됐으면 None."""
        if self.day is None or (self.today() - self.day).days >= KEEP_DAYS:
            return None
        return self.items

    async def refresh(self) -> None:
        today = self.today()
        if self.day == today:
            return
        known = {p.venue.id: p.venue for p in self.items}
        items = await self.fetch(today.isoformat(), (today + timedelta(days=DAYS - 1)).isoformat(), known)
        unread = sum(times_on(p.schedule, p.first_day) is None for p in items)
        log.log(logging.WARNING if unread else logging.INFO, "[kopis] 공연 %d건, 시간을 읽지 못해 뺀 것 %d건", len(items), unread)
        self.day, self.items = today, items

    async def keep_fresh(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception as e:  # 공연을 못 받아도 영화는 계속 돈다
                log.warning("[kopis] 새로 받지 못함: %s", e)
            await asyncio.sleep(RETRY)


@dataclass(frozen=True)
class StagePick:
    show: Performance
    date: str
    start: str
    km: float
    travel: Travel
    holiday: bool


@dataclass(frozen=True)
class StageFound:
    picks: tuple[StagePick, ...]
    origin: Point
    note: str | None = None


def pick(items: tuple[Performance, ...], origin: Point, day: str, time: TimeRange, now: datetime) -> tuple[StagePick, ...]:
    """그날 도착할 수 있는 공연을 시작이 빠른 순(같으면 가까운 순)으로. 공연마다 가장 빠른 시각 1개."""
    now_min = now.hour * 60 + now.minute if day == now.date().isoformat() else None
    out = []
    for p in items:
        km = haversine_km(origin, p.venue)
        if km > MAX_KM or not p.first_day <= day <= p.last_day:
            continue
        on = times_on(p.schedule, day)
        if on is None:  # 형식 밖의 글이면 추측하지 않는다
            continue
        travel = estimate_travel(km)
        earliest = time.start if now_min is None else max(time.start, now_min + travel.minutes + SPARE)
        ok = [t for t in on.times if to_min(t) >= earliest and (time.end is None or to_min(t) <= time.end)]
        if ok:
            out.append(StagePick(p, day, min(ok, key=to_min), km, travel, on.holiday))
    return tuple(sorted(out, key=lambda x: (to_min(x.start), x.km))[:COUNT])


async def search_stage(q: Query, deps: Deps) -> Fix | StageFound | None:
    """날짜를 비우면 오늘, 시간을 비우면 지금부터. 공연 정보를 아직 못 받았으면 None."""
    items = deps.stages()
    if items is None:
        return None
    now = deps.now()
    today = now.date()
    day = parse_day(q.day, now) if q.day.strip() else today.isoformat()
    last = (today + timedelta(days=DAYS - 1)).isoformat()
    if day is None:
        return Fix("day", '"오늘", "내일", "12월 25일"처럼 적어 주세요.')
    if not today.isoformat() <= day <= last:
        return Fix("day", f"공연은 오늘부터 {say_date(last)}까지 찾을 수 있어요.")
    time = parse_time(q.time) if q.time.strip() else TimeRange(0)
    if time is None:
        return Fix("time", '"19:00", "19", "12~15"처럼 적어 주세요.')
    origin = await resolve_origin(q.place, q.lat, q.lng, deps)
    if isinstance(origin, Fix):
        return origin

    # 완화 순서: 그 시간 → (끝 시각을 적었으면) 그날 그 뒤 → 다음 날 같은 시간
    steps = [(day, time, None)]
    if time.end is not None:
        steps.append((day, TimeRange(time.start), f"{hhmm(time.start)}~{hhmm(time.end)}에는 맞는 공연이 없어서 그 뒤 공연을 보여 드려요."))
    nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    if nxt <= last:
        steps.append((nxt, time, f"{say_date(day)}에는 맞는 공연이 없어서 다음 날인 {say_date(nxt)} 공연을 보여 드려요."))
    for d, t, note in steps:
        if picks := pick(items, origin, d, t, now):
            return StageFound(picks, origin, note)
    return StageFound((), origin)
