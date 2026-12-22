// 롯데시네마 웹사이트가 쓰는 공개 조회 주소. robots.txt가 허용한다(2026-12-22 확인).
// 받은 데이터는 저장하지 않고 메모리에만 잠깐 둔다.

const URL = 'https://www.lottecinema.co.kr/LCWS/Ticketing/TicketingData.aspx';
const HOME_TTL = 60 * 60 * 1000;
const SEQ_TTL = 5 * 60 * 1000;

export type Cinema = { id: string; name: string; lat: number; lng: number }; // id = "1|0004|9047"
export type Movie = { code: string; name: string };
export type LotteHome = { cinemas: Cinema[]; movies: Movie[]; dates: string[] };
export type PlaySeq = {
  start: string;
  end: string;
  screen: string;
  seatsLeft: number;
  totalSeats: number;
  movie?: Movie; // 영화 코드를 비워 지점의 모든 영화를 받을 때 쓴다
};

type Fetch = typeof fetch;

async function post(method: string, extra: Record<string, string>, f: Fetch): Promise<any> {
  const body = new FormData();
  body.append(
    'paramList',
    JSON.stringify({ MethodName: method, channelType: 'HO', osType: 'W', osVersion: 'Mozilla/5.0', ...extra })
  );
  const res = await f(URL, { method: 'POST', body, headers: { 'User-Agent': 'Mozilla/5.0' }, signal: AbortSignal.timeout(10000) });
  if (!res.ok) throw new Error(`롯데시네마 응답 ${res.status}`);
  const d = await res.json();
  if (d.IsOK !== 'true' && d.IsOK !== true) throw new Error(`롯데시네마 오류: ${d.ResultMessage ?? ''}`);
  return d;
}

const cache = new Map<string, { at: number; value: unknown }>();
async function cached<T>(key: string, ttl: number, load: () => Promise<T>): Promise<T> {
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < ttl) return hit.value as T;
  const value = await load();
  cache.set(key, { at: Date.now(), value });
  return value;
}
export const clearLotteCache = () => cache.clear();

export function getLotteHome(f: Fetch = fetch): Promise<LotteHome> {
  return cached('home', HOME_TTL, async () => {
    const d = await post('GetTicketingPageTOBE', { memberOnNo: '0' }, f);
    const seen = new Set<number>();
    const cinemas: Cinema[] = [];
    // 같은 지점이 지역 목록(DivisionCode 1)과 특별관 목록(2)에 두 번 나온다. 지역 목록 쪽을 쓴다.
    for (const c of [...d.Cinemas.Cinemas.Items].sort((a: any, b: any) => a.DivisionCode - b.DivisionCode)) {
      if (seen.has(c.CinemaID) || !c.Latitude) continue;
      seen.add(c.CinemaID);
      cinemas.push({
        id: `${c.DivisionCode}|${c.DetailDivisionCode}|${c.CinemaID}`,
        name: c.CinemaNameKR,
        lat: Number(c.Latitude),
        lng: Number(c.Longitude),
      });
    }
    const movies: Movie[] = d.Movies.Movies.Items.filter((m: any) => m.RepresentationMovieCode !== 'AD').map((m: any) => ({
      code: String(m.RepresentationMovieCode),
      name: m.MovieNameKR,
    }));
    const dates: string[] = d.MoviePlayDates.Items.Items.map((x: any) => String(x.PlayDate).slice(0, 10));
    return { cinemas, movies, dates };
  });
}

export function getPlaySeqs(cinemaId: string, date: string, movieCode: string, f: Fetch = fetch): Promise<PlaySeq[]> {
  return cached(`seq:${cinemaId}:${date}:${movieCode}`, SEQ_TTL, async () => {
    const d = await post('GetPlaySequence', { playDate: date, cinemaID: cinemaId, representationMovieCode: movieCode }, f);
    return (d.PlaySeqs?.Items ?? [])
      .map((s: any) => ({
        start: s.StartTime,
        end: s.EndTime,
        screen: s.ScreenNameKR,
        seatsLeft: Number(s.BookingSeatCount),
        totalSeats: Number(s.TotalSeatCount),
        ...(movieCode ? {} : { movie: { code: String(s.RepresentationMovieCode), name: s.MovieNameKR } }),
      }))
      .sort((a: PlaySeq, b: PlaySeq) => a.start.localeCompare(b.start));
  });
}

// 영화만 미리 선택된 예매 페이지. 지점·회차까지 고르는 링크는 네이버 제휴 경로뿐이라 쓰지 않는다.
export const lotteBookingUrl = (m: Movie) =>
  `https://www.lottecinema.co.kr/NLCHS/Ticketing?movieCd=${encodeURIComponent(m.code)}&movieName=${encodeURIComponent(m.name)}`;
