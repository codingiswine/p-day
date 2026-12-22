import { Movie } from './lotte';

export type MovieMatch = { ok: true; movie: Movie } | { ok: false; candidates: Movie[] };

// "(인피니티비전)어벤져스: 둠스데이" → "어벤져스둠스데이", "듄: 파트 3" → "듄3"
const norm = (s: string) =>
  s
    .replace(/^\([^)]*\)/, '')
    .replace(/파트|part/gi, '')
    .replace(/[^0-9a-z가-힣]/gi, '')
    .toLowerCase();

export function matchMovie(query: string, movies: Movie[]): MovieMatch {
  const q = norm(query);
  if (!q) return { ok: false, candidates: [] };
  const exact = movies.filter((m) => norm(m.name) === q);
  const hits = exact.length ? exact : movies.filter((m) => norm(m.name).includes(q) || q.includes(norm(m.name)));
  // 특별관 이름이 붙은 같은 영화는 일반 상영을 고른다.
  // ponytail: 특별관 회차는 빠진다. 필요하면 같은 이름의 코드를 모두 조회한다.
  const plain = hits.filter((m) => !m.name.startsWith('('));
  const pool = plain.length ? plain : hits;
  const byName = [...new Map(pool.map((m) => [norm(m.name), m])).values()];
  if (byName.length === 1) return { ok: true, movie: byName[0] };
  return { ok: false, candidates: byName.slice(0, 3) };
}
