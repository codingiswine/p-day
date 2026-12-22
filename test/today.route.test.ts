import express from 'express';
import path from 'path';
import request from 'supertest';
import { todayRouter } from '../src/routes/today';
import { Deps } from '../src/today/movie/search';

const deps = (over: Partial<Deps> = {}): Deps => ({
  home: async () => ({
    cinemas: [{ id: '1|1|1', name: '충장로', lat: 35.148, lng: 126.915 }],
    movies: [{ code: '77', name: '듄: 파트 3' }],
    dates: ['2026-12-22'],
  }),
  seqs: async () => [{ start: '19:20', end: '22:01', screen: '9관', seatsLeft: 41, totalSeats: 43 }],
  geocode: async () => ({ name: '충장로', lat: 35.149, lng: 126.914 }),
  car: async () => ({ minutes: 3, km: 0.5, taxiFare: 4800 }),
  walk: async () => ({ minutes: 4, km: 0.3 }),
  now: new Date(2026, 11, 22, 10, 0),
  ...over,
});

function app(d: () => Deps) {
  const a = express();
  a.set('view engine', 'ejs');
  a.set('views', path.join(__dirname, '../src/views'));
  a.use(todayRouter(d));
  return a;
}

describe('P의 하루 화면', () => {
  it('첫 화면: 문장, 예시 영화, 이전 버전 링크', async () => {
    const r = await request(app(() => deps())).get('/');
    expect(r.status).toBe(200);
    expect(r.text).toContain('근처에서 볼래요.');
    expect(r.text).toContain('value="듄: 파트 3"');
    expect(r.text).toContain('href="/movies"');
  });

  it('추천: 극장·회차·이유·롯데 링크(새 탭)', async () => {
    const r = await request(app(() => deps())).get('/today/movie').query({ movie: '듄3', day: '오늘', time: '저녁 7시', place: '충장로' });
    expect(r.status).toBe(200);
    expect(r.text).toContain('롯데시네마 충장로에서<br>저녁 7시 20분에 보세요');
    expect(r.text).toContain('걸어서 4분이면 도착해요.');
    expect(r.text).toContain('저녁 7시 6분에 출발하면');
    expect(r.text).toContain('href="https://www.lottecinema.co.kr/NLCHS/Ticketing?movieCd=77');
    expect(r.text).toContain('target="_blank" rel="noopener"');
  });

  it('빈칸이면 입력 화면에 그 칸을 표시', async () => {
    const r = await request(app(() => deps())).get('/today/movie').query({ movie: '', day: '오늘', time: '저녁 7시', place: '충장로' });
    expect(r.text).toContain('보고 싶은 영화를 적어 주세요.');
    expect(r.text).toMatch(/name="movie"[^>]*aria-invalid="true"/);
  });

  it('입력값은 이스케이프된다', async () => {
    const r = await request(app(() => deps())).get('/').query({ movie: '"><script>x</script>', day: '', time: '', place: '' });
    expect(r.text).not.toContain('<script>x</script>');
  });

  it('외부 서비스 오류면 다시 시도 화면', async () => {
    const r = await request(app(() => deps({ home: async () => { throw new Error('down'); } })))
      .get('/today/movie')
      .query({ movie: '듄3', day: '오늘', time: '저녁 7시', place: '충장로' });
    expect(r.status).toBe(502);
    expect(r.text).toContain('다시 시도');
  });

  it('가는 길: 좌표가 이상하면 400', async () => {
    const r = await request(app(() => deps())).get('/today/route').query({ name: 'x', flat: 'abc', flng: '1', tlat: '1', tlng: '1' });
    expect(r.status).toBe(400);
  });
});

describe('지금 볼 수 있는 영화', () => {
  const nowDeps = () =>
    deps({
      now: new Date(2026, 11, 22, 13, 0),
      seqs: async (_id, _d, code) =>
        code === ''
          ? [{ start: '13:30', end: '15:30', screen: '3관', seatsLeft: 12, totalSeats: 40, movie: { code: '88', name: '가짜 영화' } }]
          : [],
    });

  it('첫 화면 맨 위에 버튼', async () => {
    const r = await request(app(() => deps())).get('/');
    expect(r.text).toMatch(/formaction="\/today\/now"[^>]*>지금 볼 수 있는 영화!!/);
    expect(r.text.indexOf('지금 볼 수 있는 영화!!')).toBeLessThan(r.text.indexOf('색칠된 칸을 눌러'));
  });

  it('추천 목록과 롯데 링크', async () => {
    const r = await request(app(nowDeps)).get('/today/now').query({ place: '충장로' });
    expect(r.status).toBe(200);
    expect(r.text).toContain('가짜 영화');
    expect(r.text).toContain('오후 1시 30분 시작 (30분 뒤)');
    expect(r.text).toContain('movieCd=88');
  });

  it('위치가 없으면 입력 화면에 위치 칸 표시', async () => {
    const r = await request(app(nowDeps)).get('/today/now').query({ place: '' });
    expect(r.text).toMatch(/name="place"[^>]*aria-invalid="true"/);
  });
});
