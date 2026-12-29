"""로그인 없이 쓰는 화면이 유료·한도 API를 부르므로 IP별·하루 단위로 막는다."""
import time
from collections.abc import Callable
from datetime import date

from fastapi import HTTPException, Request


def hit_limit(max_hits: int, window_s: float) -> Callable[[str], bool]:
    """key마다 최근 window_s초 요청 수를 센다. max_hits를 넘으면 True.
    ponytail: 프로세스 메모리에 둔다. 서버를 여러 대로 늘리면 Redis로 옮긴다."""
    hits: dict[str, list[float]] = {}

    def over(key: str) -> bool:
        now = time.monotonic()
        recent = [t for t in hits.get(key, []) if now - t < window_s]
        recent.append(now)
        hits[key] = recent
        if len(hits) > 10_000:
            for k in [k for k, v in hits.items() if now - v[-1] >= window_s]:
                del hits[k]
        return len(recent) > max_hits

    return over


def per_ip(max_hits: int, window_s: float = 60):
    over = hit_limit(max_hits, window_s)

    def dependency(request: Request) -> None:
        # 프록시 뒤에서는 uvicorn --proxy-headers --forwarded-allow-ips 로 실제 IP를 받는다.
        if over(request.client.host if request.client else "-"):
            raise HTTPException(429, "요청이 너무 많아요. 잠시 뒤 다시 시도해 주세요.")

    return dependency


def daily_cap(max_calls: int) -> Callable[[], bool]:
    """하루 호출 수. 넘으면 False."""
    state: dict = {"day": None, "used": 0}

    def take() -> bool:
        today = date.today()
        if state["day"] != today:
            state.update(day=today, used=0)
        state["used"] += 1
        return state["used"] <= max_calls

    return take


def per_day(max_calls: int):
    """서버 전체 하루 상한. IP를 바꿔 가며 부르는 봇넷도 이 이상은 외부 API를 못 쓴다."""
    take = daily_cap(max_calls)

    def dependency() -> None:
        if not take():
            raise HTTPException(429, "오늘 이용량이 많아 검색을 멈췄어요. 내일 다시 시도해 주세요.")

    return dependency
