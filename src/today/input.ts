// 사용자가 문장 칸에 쓴 날짜·시간을 해석한다. LLM 없이 자주 쓰는 표현만 받는다.

const pad = (n: number) => String(n).padStart(2, '0');
export const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export function parseDay(text: string, now = new Date()): string | null {
  const t = text.replace(/\s/g, '');
  const rel = { 오늘: 0, 내일: 1, 모레: 2 }[t];
  if (rel !== undefined) return ymd(new Date(now.getFullYear(), now.getMonth(), now.getDate() + rel));
  let m = t.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (m) return ymd(new Date(+m[1], +m[2] - 1, +m[3]));
  m = t.match(/^(\d{1,2})(?:월|\/)(\d{1,2})일?$/);
  if (!m) return null;
  const month = +m[1] - 1;
  const day = +m[2];
  if (month > 11 || day < 1 || day > 31) return null;
  // 이미 지난 달이면 다음 해로 본다 (12월에 "1월 3일").
  const year = month < now.getMonth() ? now.getFullYear() + 1 : now.getFullYear();
  return ymd(new Date(year, month, day));
}

export type TimeRange = { from: number; to?: number }; // 자정부터 분

const PM = /(오후|저녁|밤)/;

function parseClock(text: string, pmDefault: boolean): number | null {
  const t = text.trim();
  let m = t.match(/^(\d{1,2}):(\d{2})$/);
  let h: number, min: number;
  if (m) {
    h = +m[1];
    min = +m[2];
  } else {
    m = t.match(/^(?:오전|오후|저녁|밤|아침|낮)?\s*(\d{1,2})시(?:\s*(\d{1,2})분|\s*반)?$/);
    if (!m) return null;
    h = +m[1];
    min = m[2] ? +m[2] : /반$/.test(t) ? 30 : 0;
    if ((PM.test(t) || pmDefault) && h < 12) h += 12;
  }
  if (h > 23 || min > 59) return null;
  return h * 60 + min;
}

export function parseTime(text: string): TimeRange | null {
  const [a, b] = text.split(/~|-|부터/).map((s) => s.replace(/까지$/, '').trim());
  const from = parseClock(a, false);
  if (from === null) return null;
  if (b === undefined || b === '') return { from };
  // "저녁 7시~9시"의 9시는 앞의 오후를 따른다.
  const to = parseClock(b, from >= 12 * 60 && !/오전/.test(b));
  return to === null || to <= from ? null : { from, to };
}
