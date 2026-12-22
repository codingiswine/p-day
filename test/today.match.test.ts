import { matchMovie } from '../src/today/movie/match';

const MOVIES = [
  { code: '1', name: '듄: 파트 3' },
  { code: '2', name: '어벤져스: 둠스데이' },
  { code: '3', name: '(인피니티비전)어벤져스: 둠스데이' },
  { code: '4', name: '극장판 짱구는 못말려: 나의 요괴 바캉스' },
  { code: '5', name: '극장판 치이카와: 인어 섬의 비밀' },
];

describe('matchMovie', () => {
  it('듄3 → 듄: 파트 3', () => expect(matchMovie('듄3', MOVIES)).toEqual({ ok: true, movie: MOVIES[0] }));
  it('띄어쓰기·문장부호 무시', () => expect(matchMovie('듄 파트3', MOVIES)).toEqual({ ok: true, movie: MOVIES[0] }));
  it('특별관 이름은 일반 상영으로', () => expect(matchMovie('어벤져스', MOVIES)).toEqual({ ok: true, movie: MOVIES[1] }));
  it('일부만 써도 하나면 찾는다', () => expect(matchMovie('짱구', MOVIES)).toEqual({ ok: true, movie: MOVIES[3] }));
  it('여러 영화에 걸리면 후보', () => {
    const r = matchMovie('극장판', MOVIES);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.candidates.map((m) => m.code)).toEqual(['4', '5']);
  });
  it('없으면 빈 후보', () => expect(matchMovie('없는영화', MOVIES)).toEqual({ ok: false, candidates: [] }));
});
