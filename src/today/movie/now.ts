import { haversineKm } from '../../agent/geo';
import { ymd } from '../input';
import { Point } from '../tmap';
import { Movie, lotteBookingUrl } from './lotte';
import { Deps, Query, resolveFrom, PLACE_NOT_FOUND } from './search';

// "지금 볼 수 있는 영화": 위치만 받아, 지금 출발해서 도착할 수 있는 오늘 회차 중
// 영화별로 가장 빠른 것을 골라 시작이 빠른 순으로 3편. 가장 가까운 지점부터 채운다. LLM은 쓰지 않는다.

export type NowPick = {
  movie: Movie;
  theater: { name: string; km: number };
  start: string;
  inMinutes: number;
  seatsLeft: number;
  travel: { mode: 'walk' | 'car'; minutes: number };
  bookingUrl: string;
};
export type NowResult =
  | { kind: 'fix'; message: string }
  | { kind: 'now'; from: Point; picks: NowPick[] };

const COUNT = 3;
const THEATERS = 3;
const MAX_KM = 20;
const SPARE = 5; // 도착해서 자리에 앉을 여유(분)

// TMAP을 부르지 않고 거리로 이동 시간을 어림한다. 도로는 직선보다 약 1.3배 길다.
// ponytail: 어림값이다. 정확해야 하면 추천 3편의 극장만 TMAP으로 다시 잰다.
export function estimateTravel(km: number): { mode: 'walk' | 'car'; minutes: number } {
  const road = km * 1.3;
  if (road <= 1.5) return { mode: 'walk', minutes: Math.max(1, Math.round((road / 4.5) * 60)) };
  return { mode: 'car', minutes: Math.round((road / 25) * 60) + 5 };
}

const toMin = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
};
// 특별관 이름이 붙어도 같은 영화로 본다.
const key = (name: string) => name.replace(/^\([^)]*\)/, '').replace(/\s/g, '');

export async function searchNow(q: Pick<Query, 'place' | 'lat' | 'lng'>, deps: Deps): Promise<NowResult> {
  if (!q.place.trim() && !(q.lat && q.lng)) return { kind: 'fix', message: '위치를 적거나 현재 위치로 채워 주세요.' };
  const from = await resolveFrom(q, deps);
  if (!from) return { kind: 'fix', message: PLACE_NOT_FOUND };

  const now = deps.now ?? new Date();
  const nowMin = now.getHours() * 60 + now.getMinutes();
  const home = await deps.home();
  const near = home.cinemas
    .map((c) => ({ c, km: haversineKm(from, c) }))
    .filter((x) => x.km <= MAX_KM)
    .sort((a, b) => a.km - b.km)
    .slice(0, THEATERS);

  const picks: NowPick[] = [];
  const seen = new Set<string>();
  for (const { c, km } of near) {
    const travel = estimateTravel(km);
    const seqs = await deps.seqs(c.id, ymd(now), '').catch(() => []);
    const firstByMovie = new Map<string, (typeof seqs)[number]>();
    for (const s of seqs) {
      if (!s.movie || s.seatsLeft <= 0 || toMin(s.start) < nowMin + travel.minutes + SPARE) continue;
      const k = key(s.movie.name);
      if (seen.has(k)) continue;
      const cur = firstByMovie.get(k);
      if (!cur || toMin(s.start) < toMin(cur.start)) firstByMovie.set(k, s);
    }
    const ordered = [...firstByMovie.entries()].sort((a, b) => toMin(a[1].start) - toMin(b[1].start));
    for (const [k, s] of ordered) {
      if (picks.length === COUNT) break;
      seen.add(k);
      picks.push({
        movie: s.movie!,
        theater: { name: c.name, km },
        start: s.start,
        inMinutes: toMin(s.start) - nowMin,
        seatsLeft: s.seatsLeft,
        travel,
        bookingUrl: lotteBookingUrl(s.movie!),
      });
    }
    if (picks.length === COUNT) break;
  }
  // 고르기는 가까운 극장 우선, 보여 주기는 시작이 빠른 순.
  picks.sort((a, b) => a.inMinutes - b.inMinutes);
  return { kind: 'now', from, picks };
}
