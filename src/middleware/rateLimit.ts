import { Request, Response, NextFunction } from 'express';

// ponytail: 프로세스 메모리 기반 제한. 서버를 여러 대로 늘리면 Redis 등 공유 저장소로 옮긴다.
export function hitLimit(max: number, windowMs: number) {
  const hits = new Map<string, number[]>();
  return (key: string) => {
    const now = Date.now();
    const recent = (hits.get(key) ?? []).filter((t) => now - t < windowMs);
    recent.push(now);
    hits.set(key, recent);
    if (hits.size > 10_000) for (const [k, v] of hits) if (now - v[v.length - 1] >= windowMs) hits.delete(k);
    return recent.length > max;
  };
}

// IP별 분당 요청 제한. 프록시 뒤에 둘 때는 TRUST_PROXY를 켜야 req.ip가 실제 사용자 IP가 된다.
export function perIp(max: number, windowMs = 60_000) {
  const over = hitLimit(max, windowMs);
  return (req: Request, res: Response, next: NextFunction) => {
    if (!over(req.ip ?? '')) return next();
    res.status(429);
    if (req.accepts(['html', 'json']) === 'json') return res.json({ error: '요청이 많습니다. 잠시 후 다시 시도해 주세요.' });
    res.render('error', { status: 429, message: '요청이 많습니다. 잠시 후 다시 시도해 주세요.' });
  };
}

// 하루 전체 호출 상한(서버 시각 기준 날짜가 바뀌면 초기화). 넘으면 false.
export function dailyCap(max: number) {
  let day = '';
  let used = 0;
  return () => {
    const today = new Date().toDateString();
    if (today !== day) [day, used] = [today, 0];
    return ++used <= max;
  };
}
