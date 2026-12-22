import { searchMovie, Deps, Query } from '../src/today/movie/search';
import { PlaySeq } from '../src/today/movie/lotte';

const now = new Date(2026, 11, 22, 10, 0);
const HOME = {
  cinemas: [
    { id: '1|1|1', name: '가까운점', lat: 35.148, lng: 126.915 },
    { id: '1|1|2', name: '중간점', lat: 35.155, lng: 126.912 },
    { id: '1|1|3', name: '먼점', lat: 35.16, lng: 126.81 },
    { id: '1|1|4', name: '서울점', lat: 37.5, lng: 127.0 }, // 20km 밖
  ],
  movies: [
    { code: '77', name: '듄: 파트 3' },
    { code: '78', name: '극장판 A' },
    { code: '79', name: '극장판 B' },
  ],
  dates: ['2026-12-22', '2026-12-23'],
};
const seq = (start: string, seatsLeft = 30): PlaySeq => ({ start, end: '23:00', screen: '1관', seatsLeft, totalSeats: 40 });
const SEQS: Record<string, PlaySeq[]> = {
  '1|1|1': [seq('09:00'), seq('19:30', 0), seq('20:10')],
  '1|1|2': [seq('19:10'), seq('21:00')],
  '1|1|3': [seq('19:40')],
  '1|1|4': [seq('19:00')],
};

const deps = (over: Partial<Deps> = {}): Deps & { seqs: jest.Mock } =>
  ({
    home: async () => HOME,
    seqs: jest.fn(async (id: string) => SEQS[id] ?? []),
    geocode: async () => ({ name: '충장로', lat: 35.148, lng: 126.914 }),
    car: async () => ({ minutes: 5, km: 1, taxiFare: 4800 }),
    walk: async () => ({ minutes: 9, km: 0.6 }),
    now,
    ...over,
  }) as any;

const Q: Query = { movie: '듄3', day: '오늘', time: '저녁 7시', place: '광주 충장로' };

describe('searchMovie', () => {
  it('20km 안 지점만, 매진 제외, 규칙이면 가장 가까운 곳의 이른 회차', async () => {
    const d = deps();
    const r = await searchMovie(Q, d);
    expect(d.seqs.mock.calls.map((c) => c[0]).sort()).toEqual(['1|1|1', '1|1|2', '1|1|3']);
    expect(r.kind).toBe('ok');
    if (r.kind !== 'ok') return;
    expect(r.best).toMatchObject({ name: '가까운점', start: '20:10', by: 'rule', walk: { minutes: 9 }, car: { taxiFare: 4800 } });
    expect(r.others.map((o) => [o.name, o.showings.map((s) => s.start)])).toEqual([
      ['중간점', ['19:10', '21:00']],
      ['먼점', ['19:40']],
    ]);
    expect(r.bookingUrl).toContain('movieCd=77');
  });

  it('시간 범위는 그 사이 시작만', async () => {
    // 19:00~19:30: 가까운점 19:30은 매진, 먼점 19:40은 범위 밖 → 중간점 19:10만 남는다.
    const r = await searchMovie({ ...Q, time: '19:00~19:30' }, deps());
    expect(r).toMatchObject({ kind: 'ok', best: { name: '중간점', start: '19:10' }, others: [] });
  });

  it('맞는 회차가 없으면 시간대 밖 가장 가까운 회차', async () => {
    const r = await searchMovie({ ...Q, time: '밤 11시' }, deps());
    expect(r).toMatchObject({ kind: 'none', nearest: { name: '중간점', start: '21:00' } });
  });

  it('오늘은 이미 지난 회차를 빼고 찾는다', async () => {
    const r = await searchMovie({ ...Q, time: '오전 8시' }, deps({ now: new Date(2026, 11, 22, 19, 35) }));
    expect(r.kind === 'ok' && r.best.start).toBe('20:10');
  });

  it('현재 위치 좌표가 있으면 카카오를 부르지 않는다', async () => {
    const geocode = jest.fn();
    await searchMovie({ ...Q, place: '', lat: '35.148', lng: '126.914' }, deps({ geocode }));
    expect(geocode).not.toHaveBeenCalled();
  });

  it.each([
    [{ movie: '' }, 'movie'],
    [{ day: '언젠가' }, 'day'],
    [{ day: '12월 30일' }, 'day'], // 예매 기간 밖
    [{ time: '아무때나' }, 'time'],
    [{ place: '' }, 'place'],
    [{ movie: '없는 영화' }, 'movie'],
  ])('%o → %s 칸 고치기', async (over, field) => {
    expect(await searchMovie({ ...Q, ...over }, deps())).toMatchObject({ kind: 'fix', field });
  });

  it('애매한 영화는 후보를 준다', async () => {
    expect(await searchMovie({ ...Q, movie: '극장판' }, deps())).toMatchObject({
      kind: 'fix',
      field: 'movie',
      options: ['극장판 A', '극장판 B'],
    });
  });

  it('위치를 못 찾으면 위치 칸', async () => {
    expect(await searchMovie(Q, deps({ geocode: async () => null }))).toMatchObject({ kind: 'fix', field: 'place' });
  });
});
