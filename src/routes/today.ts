import { Router } from 'express';
import { asyncHandler } from '../middleware/asyncHandler';
import { openaiLlm } from '../agent/llm';
import { geocode } from '../today/kakao';
import { carRoute, walkRoute, transitRoutes, formatLeg, kakaoMapUrl } from '../today/tmap';
import { getLotteHome, getPlaySeqs } from '../today/movie/lotte';
import { searchMovie, Deps, Query, TodayResult } from '../today/movie/search';
import { searchNow } from '../today/movie/now';

// 크레딧이 없거나 키가 없어도 규칙으로 고르므로 LLM은 선택 사항이다.
function defaultLlm() {
  if (!process.env.OPENAI_API_KEY) return undefined;
  return openaiLlm(process.env.TODAY_MODEL || 'gpt-5.4-mini');
}

export const realDeps = (): Deps => ({
  home: () => getLotteHome(),
  seqs: (id, date, code) => getPlaySeqs(id, date, code),
  geocode: (t) => geocode(t),
  car: (a, b) => carRoute(a, b),
  walk: (a, b) => walkRoute(a, b),
  llm: defaultLlm(),
});

const str = (v: unknown) => (typeof v === 'string' ? v.slice(0, 60) : '');
const num = (v: unknown) => {
  const n = Number(v);
  return typeof v === 'string' && v !== '' && Number.isFinite(n) ? n : null;
};

export function todayRouter(makeDeps: () => Deps = realDeps) {
  const r = Router();

  r.get(
    '/',
    asyncHandler(async (req, res) => {
      // "문장 고치기"로 돌아오면 쓴 값을 그대로 채운다.
      if (req.query.movie !== undefined) {
        const q = { movie: str(req.query.movie), day: str(req.query.day), time: str(req.query.time), place: str(req.query.place) };
        return res.render('today/prompt', { q, fix: null });
      }
      // 첫 화면 예시는 지금 예매율 1위 영화. 롯데가 안 되면 빈칸으로 둔다.
      const movie = await makeDeps()
        .home()
        .then((h) => h.movies[0]?.name ?? '')
        .catch(() => '');
      res.render('today/prompt', { q: { movie, day: '오늘', time: '저녁 7시', place: '' }, fix: null });
    })
  );

  r.get(
    '/today/movie',
    asyncHandler(async (req, res) => {
      const q: Query = {
        movie: str(req.query.movie),
        day: str(req.query.day),
        time: str(req.query.time),
        place: str(req.query.place),
        lat: str(req.query.lat),
        lng: str(req.query.lng),
      };
      let result: TodayResult;
      try {
        result = await searchMovie(q, makeDeps());
      } catch (e) {
        console.error(e);
        return res.status(502).render('today/result', { q, result: null });
      }
      if (result.kind === 'fix') return res.render('today/prompt', { q, fix: result });
      if (result.kind === 'ok' && result.usage) console.log(`[today] llm tokens in=${result.usage.input} out=${result.usage.output}`);
      res.render('today/result', { q, result });
    })
  );

  // 첫 화면 맨 위 "지금 볼 수 있는 영화!!". 위치만 쓴다.
  r.get(
    '/today/now',
    asyncHandler(async (req, res) => {
      const q = { movie: str(req.query.movie), day: str(req.query.day), time: str(req.query.time), place: str(req.query.place), lat: str(req.query.lat), lng: str(req.query.lng) };
      try {
        const result = await searchNow(q, makeDeps());
        if (result.kind === 'fix') return res.render('today/prompt', { q, fix: { field: 'place', message: result.message } });
        res.render('today/now', { q, result });
      } catch (e) {
        console.error(e);
        res.status(502).render('today/result', { q, result: null });
      }
    })
  );

  // "가는 길 보기". 대중교통은 무료 한도가 작아 이때만 부른다.
  r.get(
    '/today/route',
    asyncHandler(async (req, res) => {
      const [flat, flng, tlat, tlng] = ['flat', 'flng', 'tlat', 'tlng'].map((k) => num(req.query[k]));
      const name = str(req.query.name);
      if ([flat, flng, tlat, tlng].some((v) => v === null || Math.abs(v) > 180) || !name) {
        return res.status(400).json({ error: '잘못된 요청' });
      }
      const a = { lat: flat!, lng: flng! };
      const b = { lat: tlat!, lng: tlng! };
      const [car, walk] = await Promise.all([carRoute(a, b), walkRoute(a, b)]);
      // 걸어서 15분 안이면 대중교통을 묻지 않는다. TMAP도 가까우면 결과를 주지 않고, 무료 한도도 아낀다.
      const near = walk !== null && walk.minutes <= 15;
      const transit = near ? null : await transitRoutes(a, b);
      res.json({
        car,
        walk,
        near,
        transit: transit?.map((t) => ({ ...t, legs: t.legs.map(formatLeg) })) ?? null,
        kakaoUrl: kakaoMapUrl(name, b),
      });
    })
  );

  return r;
}
