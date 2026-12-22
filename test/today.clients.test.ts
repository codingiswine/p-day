import { getLotteHome, getPlaySeqs, clearLotteCache, lotteBookingUrl } from '../src/today/movie/lotte';
import { carRoute, transitRoutes, formatLeg, walkRoute } from '../src/today/tmap';
import { geocode } from '../src/today/kakao';

// 실제 응답 구조를 따르되 값은 직접 만든 가짜다.
const json = (body: unknown, status = 200) =>
  jest.fn(async (_url: any, _init?: any) => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch & jest.Mock;

const A = { lat: 35.1, lng: 126.9 };
const B = { lat: 35.2, lng: 126.95 };

beforeEach(() => {
  clearLotteCache();
  process.env.TMAP_APP_KEY = 'test-tmap';
  process.env.KAKAO_REST_API_KEY = 'test-kakao';
  delete process.env.TMAP_TRANSIT_APP_KEY;
});

describe('롯데시네마', () => {
  const home = {
    IsOK: 'true',
    Cinemas: {
      Cinemas: {
        Items: [
          { DivisionCode: 2, DetailDivisionCode: '0300', CinemaID: 10, CinemaNameKR: '가짜점', Latitude: '35.1', Longitude: '126.9' },
          { DivisionCode: 1, DetailDivisionCode: '0004', CinemaID: 10, CinemaNameKR: '가짜점', Latitude: '35.1', Longitude: '126.9' },
          { DivisionCode: 1, DetailDivisionCode: '0004', CinemaID: 11, CinemaNameKR: '좌표없음', Latitude: '', Longitude: '' },
        ],
      },
    },
    Movies: { Movies: { Items: [{ RepresentationMovieCode: '77', MovieNameKR: '가짜 영화' }, { RepresentationMovieCode: 'AD', MovieNameKR: '광고' }] } },
    MoviePlayDates: { Items: { Items: [{ PlayDate: '2026-12-22' }] } },
  };

  it('지점은 한 번만, 지역 목록 쪽 id로, 좌표 없는 곳은 뺀다. 두 번째는 캐시', async () => {
    const f = json(home);
    const h = await getLotteHome(f);
    expect(h.cinemas).toEqual([{ id: '1|0004|10', name: '가짜점', lat: 35.1, lng: 126.9 }]);
    expect(h.movies).toEqual([{ code: '77', name: '가짜 영화' }]);
    expect(h.dates).toEqual(['2026-12-22']);
    await getLotteHome(f);
    expect(f).toHaveBeenCalledTimes(1);
    const body = (f.mock.calls[0][1] as RequestInit).body as FormData;
    expect(JSON.parse(String(body.get('paramList'))).MethodName).toBe('GetTicketingPageTOBE');
  });

  it('회차는 시작 시각 순', async () => {
    const f = json({
      IsOK: 'true',
      PlaySeqs: {
        Items: [
          { StartTime: '19:20', EndTime: '22:01', ScreenNameKR: '9관', BookingSeatCount: 41, TotalSeatCount: 43 },
          { StartTime: '10:20', EndTime: '13:01', ScreenNameKR: '9관', BookingSeatCount: 0, TotalSeatCount: 43 },
        ],
      },
    });
    const s = await getPlaySeqs('1|0004|10', '2026-12-22', '77', f);
    expect(s.map((x) => x.start)).toEqual(['10:20', '19:20']);
    expect(s[1]).toEqual({ start: '19:20', end: '22:01', screen: '9관', seatsLeft: 41, totalSeats: 43 });
  });

  it('오류 응답은 예외', async () => {
    await expect(getPlaySeqs('x', 'd', 'm', json({ IsOK: 'false', ResultMessage: '실패' }))).rejects.toThrow('실패');
  });

  it('예매 링크는 영화만 고른다', () => {
    expect(lotteBookingUrl({ code: '25267', name: '듄: 파트 3' })).toBe(
      'https://www.lottecinema.co.kr/NLCHS/Ticketing?movieCd=25267&movieName=%EB%93%84%3A%20%ED%8C%8C%ED%8A%B8%203'
    );
  });
});

describe('TMAP', () => {
  it('자동차: 분·km·택시 요금', async () => {
    const f = json({ features: [{ properties: { totalTime: 780, totalDistance: 4400, taxiFare: 7500 } }] });
    expect(await carRoute(A, B, f)).toEqual({ minutes: 13, km: 4.4, taxiFare: 7500 });
    expect((f.mock.calls[0][1] as RequestInit).headers).toMatchObject({ appKey: 'test-tmap' });
  });

  it('도보', async () => {
    const f = json({ features: [{ properties: { totalTime: 2880, totalDistance: 3600 } }] });
    expect(await walkRoute(A, B, f)).toEqual({ minutes: 48, km: 3.6 });
  });

  it('403이나 키 없음은 null', async () => {
    expect(await carRoute(A, B, json({ error: {} }, 403))).toBeNull();
    delete process.env.TMAP_APP_KEY;
    const f = json({});
    expect(await carRoute(A, B, f)).toBeNull();
    expect(f).not.toHaveBeenCalled();
  });

  it('대중교통: 요금 0은 null, 전용 키가 있으면 그 키', async () => {
    process.env.TMAP_TRANSIT_APP_KEY = 'test-transit';
    const f = json({
      metaData: {
        plan: {
          itineraries: [
            {
              totalTime: 1560,
              transferCount: 0,
              totalWalkTime: 360,
              fare: { regular: { totalFare: 0 } },
              legs: [
                { mode: 'WALK', sectionTime: 120 },
                { mode: 'BUS', route: '간선:송정98', sectionTime: 1140 },
                { mode: 'WALK', sectionTime: 20 },
              ],
            },
          ],
        },
      },
    });
    const r = await transitRoutes(A, B, f);
    expect((f.mock.calls[0][1] as RequestInit).headers).toMatchObject({ appKey: 'test-transit' });
    expect(r).toEqual([
      {
        minutes: 26,
        transfers: 0,
        fare: null,
        walkMinutes: 6,
        legs: [
          { mode: 'WALK', route: null, seconds: 120 },
          { mode: 'BUS', route: '간선:송정98', seconds: 1140 },
          { mode: 'WALK', route: null, seconds: 20 },
        ],
      },
    ]);
    expect(r!.flatMap((x) => x.legs).map(formatLeg)).toEqual(['도보 2분', '버스 송정98 19분', '도보 1분 미만']);
  });
});

describe('카카오', () => {
  it('첫 결과 좌표', async () => {
    const f = json({ documents: [{ place_name: '이마트 봉선점', y: '35.13', x: '126.91' }] });
    expect(await geocode('봉선동 이마트', f)).toEqual({ name: '이마트 봉선점', lat: 35.13, lng: 126.91 });
  });
  it('결과 없으면 null', async () => expect(await geocode('없는곳', json({ documents: [] }))).toBeNull());
});
