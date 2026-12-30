"""P의 하루가 다루는 값. 외부 응답은 이 모양으로 바꿔서만 안으로 들인다."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    lat: float
    lng: float


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lng: float


@dataclass(frozen=True)
class Ambiguous:
    """같은 이름의 길·동네가 여러 지역에 있다("충장로": 고양·안산·광주). 사용자가 고른다."""
    options: tuple[str, ...]


@dataclass(frozen=True)
class Cinema:
    id: str  # "1|0004|9047"
    name: str
    lat: float
    lng: float


@dataclass(frozen=True)
class Movie:
    code: str
    name: str


@dataclass(frozen=True)
class PlaySeq:
    start: str  # "19:20". 자정을 넘기면 "25:10"
    end: str
    screen: str
    seats_left: int
    total_seats: int
    movie: Movie | None = None  # 영화 코드를 비워 지점의 모든 영화를 받을 때만 채운다
    hall: str = ""  # 상영관 종류: "일반", "샤롯데", "수퍼MX4D"…
    grade: str = ""  # 관람등급: "전체", "12", "15"…


@dataclass(frozen=True)
class LotteHome:
    cinemas: tuple[Cinema, ...]
    movies: tuple[Movie, ...]
    dates: tuple[str, ...]  # "YYYY-MM-DD"


@dataclass(frozen=True)
class Venue:
    id: str  # KOPIS 시설 ID "FC001431"
    name: str
    lat: float
    lng: float


@dataclass(frozen=True)
class Performance:
    id: str  # KOPIS 공연 ID "PF132236"
    name: str
    genre: str
    venue: Venue
    first_day: str  # "YYYY-MM-DD"
    last_day: str
    schedule: str  # "화요일 ~ 금요일(20:00), 토요일(15:00,19:00)"
    runtime: str = ""
    price: str = ""
    age: str = ""
    links: tuple[tuple[str, str], ...] = ()  # (예매처 이름, 주소)
