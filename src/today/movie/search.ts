import { haversineKm } from '../../agent/geo';
import { Llm } from '../../agent/types';
import { parseDay, parseTime, ymd, TimeRange } from '../input';
import { Place } from '../kakao';
import { pickBest, Candidate } from '../pick';
import { CarRoute, WalkRoute, Point } from '../tmap';
import { Cinema, LotteHome, Movie, PlaySeq, lotteBookingUrl } from './lotte';
import { matchMovie } from './match';

export type Query = { movie: string; day: string; time: string; place: string; lat?: string; lng?: string };
export type Field = 'movie' | 'day' | 'time' | 'place';

export type Showing = { start: string; screen: string; seatsLeft: number };
export type Theater = { name: string; km: number; lat: number; lng: number };
export type Best = Theater & Showing & { reason: string; by: 'ai' | 'rule'; car: CarRoute | null; walk: WalkRoute | null };

export type TodayResult =
  | { kind: 'fix'; field: Field; message: string; options?: string[] }
  | { kind: 'none'; movie: Movie; date: string; from: Point; bookingUrl: string; nearest: (Theater & Showing) | null }
  | {
      kind: 'ok';
      movie: Movie;
      date: string;
      from: Point;
      bookingUrl: string;
      best: Best;
      others: (Theater & { showings: Showing[] })[];
      usage?: { input: number; output: number };
    };

export type Deps = {
  home: () => Promise<LotteHome>;
  seqs: (cinemaId: string, date: string, movieCode: string) => Promise<PlaySeq[]>;
  geocode: (text: string) => Promise<Place | null>;
  car: (a: Point, b: Point) => Promise<CarRoute | null>;
  walk: (a: Point, b: Point) => Promise<WalkRoute | null>;
  llm?: Llm;
  now?: Date;
};

const NEAR = 5;
const MAX_KM = 20;
const PER_THEATER = 2; // AI에 넘기는 극장당 회차 수

// "25:10"처럼 자정을 넘긴 시각도 분으로 바꾼다.
const toMin = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
};
const fmt = (min: number) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, '0')}`;

const fits = (s: PlaySeq, t: TimeRange, notBefore: number) => {
  const m = toMin(s.start);
  return s.seatsLeft > 0 && m >= Math.max(t.from, notBefore) && (t.to === undefined || m <= t.to);
};

export const PLACE_NOT_FOUND = '그 위치를 찾지 못했어요. 동네 이름이나 건물 이름으로 적어 주세요.';

// 현재 위치 좌표가 있으면 그대로, 없으면 위치 글자를 카카오로 바꾼다.
export async function resolveFrom(q: Pick<Query, 'place' | 'lat' | 'lng'>, deps: Pick<Deps, 'geocode'>): Promise<Point | null> {
  const [lat, lng] = [Number(q.lat), Number(q.lng)];
  if (q.lat && q.lng && Math.abs(lat) <= 90 && Math.abs(lng) <= 180) return { lat, lng };
  return deps.geocode(q.place);
}

export async function searchMovie(q: Query, deps: Deps): Promise<TodayResult> {
  const now = deps.now ?? new Date();
  const fix = (field: Field, message: string, options?: string[]): TodayResult => ({ kind: 'fix', field, message, options });

  if (!q.movie.trim()) return fix('movie', '보고 싶은 영화를 적어 주세요.');
  if (!q.day.trim()) return fix('day', '날짜를 적어 주세요.');
  if (!q.time.trim()) return fix('time', '시간을 적어 주세요.');
  if (!q.place.trim() && !(q.lat && q.lng)) return fix('place', '위치를 적거나 현재 위치로 채워 주세요.');

  const date = parseDay(q.day, now);
  if (!date) return fix('day', '"오늘", "내일", "12월 25일"처럼 적어 주세요.');
  const time = parseTime(q.time);
  if (!time) return fix('time', '"저녁 7시"나 "12시~15시"처럼 적어 주세요.');

  const home = await deps.home();
  if (!home.dates.includes(date)) {
    return fix('day', `롯데시네마는 ${home.dates[0]}부터 ${home.dates[home.dates.length - 1]}까지 예매할 수 있어요.`);
  }

  const m = matchMovie(q.movie, home.movies);
  if (!m.ok) {
    return m.candidates.length
      ? fix('movie', '어떤 영화인가요?', m.candidates.map((c) => c.name))
      : fix('movie', '지금 롯데시네마에서 상영하는 영화 중에 찾지 못했어요.');
  }
  const movie = m.movie;

  const from = await resolveFrom(q, deps);
  if (!from) return fix('place', PLACE_NOT_FOUND);

  const near = home.cinemas
    .map((c) => ({ c, km: haversineKm(from, c) }))
    .filter((x) => x.km <= MAX_KM)
    .sort((a, b) => a.km - b.km)
    .slice(0, NEAR);
  const bookingUrl = lotteBookingUrl(movie);
  if (near.length === 0) return { kind: 'none', movie, date, from, bookingUrl, nearest: null };

  const lists = await Promise.all(near.map(({ c }) => deps.seqs(c.id, date, movie.code).catch(() => [] as PlaySeq[])));
  const notBefore = date === ymd(now) ? now.getHours() * 60 + now.getMinutes() : 0;
  const theater = (c: Cinema, km: number): Theater => ({ name: c.name, km, lat: c.lat, lng: c.lng });
  const show = (s: PlaySeq): Showing => ({ start: s.start, screen: s.screen, seatsLeft: s.seatsLeft });

  const matched = near
    .map(({ c, km }, i) => ({ t: theater(c, km), seqs: lists[i].filter((s) => fits(s, time, notBefore)) }))
    .filter((x) => x.seqs.length > 0);

  if (matched.length === 0) {
    // 시간대 밖에서 원하는 시각과 가장 가까운 회차 하나를 함께 알려 준다.
    let nearest: (Theater & Showing) | null = null;
    let gap = Infinity;
    near.forEach(({ c, km }, i) => {
      for (const s of lists[i]) {
        if (s.seatsLeft <= 0 || toMin(s.start) < notBefore) continue;
        const g = Math.abs(toMin(s.start) - time.from);
        if (g < gap) [gap, nearest] = [g, { ...theater(c, km), ...show(s) }];
      }
    });
    return { kind: 'none', movie, date, from, bookingUrl, nearest };
  }

  const cands: { t: Theater; s: PlaySeq }[] = matched.flatMap((x) => x.seqs.slice(0, PER_THEATER).map((s) => ({ t: x.t, s })));
  // 사용자가 쓴 글자는 넣지 않고 해석한 값만 넘긴다(프롬프트 인젝션 차단).
  const wish = `${date} ${fmt(time.from)}${time.to !== undefined ? `~${fmt(time.to)}` : ' 이후'}`;
  const pick = await pickBest(
    cands.map(({ t, s }): Candidate => ({ place: t.name, km: t.km, start: s.start, seatsLeft: s.seatsLeft, totalSeats: s.totalSeats })),
    wish,
    deps.llm
  );
  const chosen = cands[pick.index];
  const [car, walk] = await Promise.all([deps.car(from, chosen.t), deps.walk(from, chosen.t)]);

  const others = matched
    .map((x) => ({
      ...x.t,
      showings: x.seqs.filter((s) => !(x.t.name === chosen.t.name && s.start === chosen.s.start)).map(show),
    }))
    .filter((x) => x.showings.length > 0);

  return {
    kind: 'ok',
    movie,
    date,
    from,
    bookingUrl,
    best: { ...chosen.t, ...show(chosen.s), reason: pick.reason, by: pick.by, car, walk },
    others,
    usage: pick.usage,
  };
}
