export type Place = { name: string; lat: number; lng: number };

// 위치 글자("광주 충장로", "봉선동 이마트") → 좌표. 카카오 키워드 검색의 첫 결과를 쓴다.
export async function geocode(text: string, f: typeof fetch = fetch): Promise<Place | null> {
  const key = process.env.KAKAO_REST_API_KEY;
  if (!key) throw new Error('KAKAO_REST_API_KEY가 없습니다.');
  const url = `https://dapi.kakao.com/v2/local/search/keyword.json?size=1&query=${encodeURIComponent(text)}`;
  const res = await f(url, { headers: { Authorization: `KakaoAK ${key}` }, signal: AbortSignal.timeout(8000) });
  if (!res.ok) throw new Error(`카카오 응답 ${res.status}`);
  const doc = (await res.json()).documents?.[0];
  return doc ? { name: doc.place_name, lat: Number(doc.y), lng: Number(doc.x) } : null;
}
