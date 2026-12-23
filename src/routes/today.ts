import { Router } from 'express';
import { asyncHandler } from '../middleware/asyncHandler';
import { openaiLlm } from '../agent/llm';
import { geocode } from '../today/kakao';
import { carRoute, walkRoute, transitRoutes, formatLeg, kakaoMapUrl } from '../today/tmap';
import { getLotteHome, getPlaySeqs } from '../today/movie/lotte';
import { searchMovie, Deps, Query, TodayResult } from '../today/movie/search';
import { searchNow } from '../today/movie/now';
import { haversineKm } from '../agent/geo';
import { perIp, dailyCap } from '../middleware/rateLimit';

// 크레딧이 없거나 키가 없어도 규칙으로 고르므로 LLM은 선택 사항이다.
// 하루 호출 상한을 넘으면 오류를 내고, pickBest가 받아서 규칙으로 고른다(요금 폭주 방지).
const llmCap = dailyCap(Number(process.env.TODAY_LLM_DAILY_CAP) || 1000);
function defaultLlm() {
  if (!process.env.OPENAI_API_KEY) return undefined;
  const llm = openaiLlm(process.env.TODAY_MODEL || 'gpt-5.4-mini');
  return ((m, t) => (llmCap() ? llm(m, t) : Promise.reject(new Error('오늘 AI 호출 상한 도달')))) as typeof llm;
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

// 가는 길: 출발지가 도착 극장에서 이만큼 안이어야 조회한다(남의 키로 아무 경로나 묻는 프록시 방지).
const ROUTE_MAX_KM = 25;
// ponytail: 같은 출발지(약 100m 단위)·극장의 경로는 10분 동안 재사용. TMAP 약관상 24시간 넘게 보관하지 않는다.
const routeCache = new Map<string, { at: number; body: unknown }>();
const ROUTE_TTL = 10 * 60_000;

export function todayRouter(makeDeps: () => Deps = realDeps) {
  const r = Router();
  // 검색 한 번에 OpenAI·TMAP·카카오를 부르므로 IP별로 묶는다.
  const searchLimit = perIp(Number(process.env.TODAY_SEARCH_PER_MIN) || 20);
  const routeLimit = perIp(Number(process.env.TODAY_ROUTE_PER_MIN) || 10);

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
    searchLimit,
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
    searchLimit,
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
    routeLimit,
    asyncHandler(async (req, res) => {
      const [flat, flng, tlat, tlng] = ['flat', 'flng', 'tlat', 'tlng'].map((k) => num(req.query[k]));
      const bad = (lat: number | null, lng: number | null) => lat === null || lng === null || Math.abs(lat) > 90 || Math.abs(lng) > 180;
      if (bad(flat, flng) || bad(tlat, tlng)) return res.status(400).json({ error: '잘못된 요청' });
      const a = { lat: flat!, lng: flng! };
      // 도착지는 실제 롯데시네마 지점이어야 하고, 이름도 요청값이 아니라 지점 목록에서 가져온다.
      const home = await makeDeps().home();
      const cinema = home.cinemas.find((c) => haversineKm(c, { lat: tlat!, lng: tlng! }) < 0.05);
      if (!cinema || haversineKm(a, cinema) > ROUTE_MAX_KM) return res.status(400).json({ error: '잘못된 요청' });

      const key = `${cinema.id}|${a.lat.toFixed(3)}|${a.lng.toFixed(3)}`;
      const hit = routeCache.get(key);
      if (hit && Date.now() - hit.at < ROUTE_TTL) return res.json(hit.body);

      const deps = makeDeps();
      const [car, walk] = await Promise.all([deps.car(a, cinema), deps.walk(a, cinema)]);
      // 걸어서 15분 안이면 대중교통을 묻지 않는다. TMAP도 가까우면 결과를 주지 않고, 무료 한도도 아낀다.
      const near = walk !== null && walk.minutes <= 15;
      const transit = near ? null : await transitRoutes(a, cinema);
      const body = {
        car,
        walk,
        near,
        transit: transit?.map((t) => ({ ...t, legs: t.legs.map(formatLeg) })) ?? null,
        kakaoUrl: kakaoMapUrl(`롯데시네마 ${cinema.name}`, cinema),
      };
      for (const [k, v] of routeCache) if (Date.now() - v.at >= ROUTE_TTL) routeCache.delete(k);
      // 대중교통 조회가 실패한 결과는 다시 물을 수 있게 남기지 않는다.
      if (near || transit) routeCache.set(key, { at: Date.now(), body });
      res.json(body);
    })
  );

  return r;
}
