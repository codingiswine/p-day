// TMAP 경로. 받은 데이터는 약관상 24시간 넘게 보관하면 안 되므로 저장하지 않는다.
// 실패하면 null을 돌려주고, 화면은 카카오맵 길찾기 링크를 대신 보여 준다.

export type Point = { lat: number; lng: number };
export type CarRoute = { minutes: number; km: number; taxiFare: number | null };
export type WalkRoute = { minutes: number; km: number };
export type TransitLeg = { mode: 'WALK' | 'BUS' | 'SUBWAY' | string; route: string | null; seconds: number };
export type TransitRoute = { minutes: number; transfers: number; fare: number | null; walkMinutes: number; legs: TransitLeg[] };

type Fetch = typeof fetch;

async function post(url: string, body: object, key: string | undefined, f: Fetch): Promise<any | null> {
  if (!key) return null;
  try {
    const res = await f(url, {
      method: 'POST',
      headers: { appKey: key, 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(10000),
    });
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

const ends = (a: Point, b: Point) => ({ startX: String(a.lng), startY: String(a.lat), endX: String(b.lng), endY: String(b.lat) });
const mins = (sec: number) => Math.max(1, Math.round(sec / 60));

export async function carRoute(a: Point, b: Point, f: Fetch = fetch): Promise<CarRoute | null> {
  const d = await post('https://apis.openapi.sk.com/tmap/routes?version=1', { ...ends(a, b), totalValue: 2 }, process.env.TMAP_APP_KEY, f);
  const p = d?.features?.[0]?.properties;
  if (!p) return null;
  return { minutes: mins(p.totalTime), km: p.totalDistance / 1000, taxiFare: p.taxiFare || null };
}

export async function walkRoute(a: Point, b: Point, f: Fetch = fetch): Promise<WalkRoute | null> {
  const d = await post(
    'https://apis.openapi.sk.com/tmap/routes/pedestrian?version=1',
    { ...ends(a, b), startName: '출발', endName: '도착' },
    process.env.TMAP_APP_KEY,
    f
  );
  const p = d?.features?.[0]?.properties;
  if (!p) return null;
  return { minutes: mins(p.totalTime), km: p.totalDistance / 1000 };
}

// 무료 한도가 하루 10건이라 "가는 길 보기"를 눌렀을 때만 부른다.
export async function transitRoutes(a: Point, b: Point, f: Fetch = fetch): Promise<TransitRoute[] | null> {
  const d = await post(
    'https://apis.openapi.sk.com/transit/routes',
    { ...ends(a, b), count: 3, format: 'json' },
    process.env.TMAP_TRANSIT_APP_KEY || process.env.TMAP_APP_KEY,
    f
  );
  const its = d?.metaData?.plan?.itineraries;
  if (!Array.isArray(its)) return null;
  return its.slice(0, 3).map((it: any) => ({
    minutes: mins(it.totalTime),
    transfers: it.transferCount ?? 0,
    // 지하철이 섞인 경로는 요금이 0으로 온다. 0원으로 보여 주지 않는다.
    fare: it.fare?.regular?.totalFare || null,
    walkMinutes: Math.round((it.totalWalkTime ?? 0) / 60),
    legs: (it.legs ?? []).map((l: any) => ({ mode: l.mode, route: l.route ?? null, seconds: l.sectionTime ?? 0 })),
  }));
}

const MODE: Record<string, string> = { WALK: '도보', BUS: '버스', SUBWAY: '지하철', EXPRESSBUS: '고속버스', TRAIN: '기차' };

// "버스 간선:송정98 19분", "도보 1분 미만"
export function formatLeg(l: TransitLeg): string {
  const route = l.route ? ` ${l.route.replace(/^[^:]*:/, '')}` : '';
  const time = l.seconds < 60 ? '1분 미만' : `${Math.round(l.seconds / 60)}분`;
  return `${MODE[l.mode] ?? l.mode}${route} ${time}`;
}

// 키도 한도도 없는 대체 길. 카카오맵이 출발지를 현재 위치로 잡는다.
export const kakaoMapUrl = (name: string, p: Point) =>
  `https://map.kakao.com/link/to/${encodeURIComponent(name)},${p.lat},${p.lng}`;
