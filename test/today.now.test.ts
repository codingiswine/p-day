import { searchNow, estimateTravel } from '../src/today/movie/now';
import { Deps } from '../src/today/movie/search';
import { PlaySeq } from '../src/today/movie/lotte';

const now = new Date(2026, 11, 22, 13, 0);
const s = (start: string, name: string, seatsLeft = 20): PlaySeq => ({
  start,
  end: '23:00',
  screen: '1관',
  seatsLeft,
  totalSeats: 40,
  movie: { code: name, name },
});
const SEQS: Record<string, PlaySeq[]> = {
  // 가까운점: 0.1km → 걸어서 2분 + 여유 5분 → 13:07 이후만
  near: [s('13:05', '너무 빠름'), s('13:20', 'A'), s('13:40', 'A'), s('13:30', '(인피니티비전)A'), s('14:00', '매진', 0), s('15:00', 'B')],
  // 중간점: 약 3km → 차로 약 14분 → 13:19 이후
  mid: [s('13:10', 'C'), s('13:50', 'C'), s('13:25', 'B')],
  far: [s('13:30', 'D')],
};
const deps = (over: Partial<Deps> = {}): Deps & { seqs: jest.Mock } =>
  ({
    home: async () => ({
      cinemas: [
        { id: 'far', name: '먼점', lat: 37.52, lng: 127.06 },
        { id: 'near', name: '가까운점', lat: 37.4985, lng: 127.0276 },
        { id: 'mid', name: '중간점', lat: 37.52, lng: 127.03 },
        { id: 'busan', name: '부산점', lat: 35.1, lng: 129.0 },
      ],
      movies: [],
      dates: [],
    }),
    seqs: jest.fn(async (id: string, _d: string, code: string) => (code === '' ? SEQS[id] ?? [] : [])),
    geocode: async () => ({ name: '강남역', lat: 37.4979, lng: 127.0276 }),
    car: async () => null,
    walk: async () => null,
    now,
    ...over,
  }) as any;

describe('estimateTravel', () => {
  it('가까우면 도보, 멀면 차', () => {
    expect(estimateTravel(0.5)).toEqual({ mode: 'walk', minutes: 9 });
    expect(estimateTravel(3)).toEqual({ mode: 'car', minutes: 14 });
  });
});

describe('searchNow', () => {
  it('가까운 지점부터, 도착 가능한 회차만, 영화마다 가장 빠른 것, 3편', async () => {
    const d = deps();
    const r = await searchNow({ place: '강남역' }, d);
    expect(r.kind).toBe('now');
    if (r.kind !== 'now') return;
    expect(r.picks.map((p) => [p.theater.name, p.movie.name, p.start])).toEqual([
      ['가까운점', 'A', '13:20'], // 13:05는 못 감, 특별관 A는 같은 영화
      ['중간점', 'C', '13:50'], // 13:10은 차로 못 감, B는 이미 가까운점에서 뽑힘
      ['가까운점', 'B', '15:00'], // 매진 제외. 보여 주기는 시작 순
    ]);
    expect(r.picks[0]).toMatchObject({ inMinutes: 20, travel: { mode: 'walk' } });
    expect(r.picks[0].bookingUrl).toContain('movieCd=A');
    expect(d.seqs.mock.calls.map((c) => [c[0], c[2]])).toEqual([
      ['near', ''],
      ['mid', ''],
    ]);
  });

  it('현재 위치 좌표면 카카오를 부르지 않는다', async () => {
    const geocode = jest.fn();
    await searchNow({ place: '', lat: '37.4979', lng: '127.0276' }, deps({ geocode }));
    expect(geocode).not.toHaveBeenCalled();
  });

  it('위치가 없거나 못 찾으면 고치기', async () => {
    expect(await searchNow({ place: '' }, deps())).toMatchObject({ kind: 'fix' });
    expect(await searchNow({ place: '없는곳' }, deps({ geocode: async () => null }))).toMatchObject({ kind: 'fix' });
  });

  it('남은 회차가 없으면 빈 목록', async () => {
    const r = await searchNow({ place: '강남역' }, deps({ now: new Date(2026, 11, 22, 23, 50) }));
    expect(r).toMatchObject({ kind: 'now', picks: [] });
  });
});
