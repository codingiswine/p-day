import { parseDay, parseTime } from '../src/today/input';

const now = new Date(2026, 11, 22, 10, 0); // 2026-12-22 10:00

describe('parseDay', () => {
  it.each([
    ['오늘', '2026-12-22'],
    ['내일', '2026-12-23'],
    ['모레', '2026-12-24'],
    ['12월 25일', '2026-12-25'],
    ['12/30', '2026-12-30'],
    ['1월 3일', '2027-01-03'], // 지난 달이면 다음 해
    ['2026-12-28', '2026-12-28'],
  ])('%s → %s', (text, want) => expect(parseDay(text, now)).toBe(want));

  it('모르는 말은 null', () => expect(parseDay('언젠가', now)).toBeNull());
});

describe('parseTime', () => {
  it.each([
    ['저녁 7시', { from: 19 * 60 }],
    ['오후 1시 30분', { from: 13 * 60 + 30 }],
    ['밤 11시', { from: 23 * 60 }],
    ['오전 10시', { from: 10 * 60 }],
    ['19:00', { from: 19 * 60 }],
    ['7시', { from: 7 * 60 }],
    ['12시~15시', { from: 12 * 60, to: 15 * 60 }],
    ['12:00 ~ 15:00', { from: 12 * 60, to: 15 * 60 }],
    ['저녁 7시~9시', { from: 19 * 60, to: 21 * 60 }],
  ])('%s', (text, want) => expect(parseTime(text)).toEqual(want));

  it('모르는 말은 null', () => {
    expect(parseTime('아무때나')).toBeNull();
    expect(parseTime('25시')).toBeNull();
  });
});
