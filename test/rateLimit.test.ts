import { hitLimit, dailyCap } from '../src/middleware/rateLimit';

it('hitLimit: 창 안에서 max번 넘으면 true, 키마다 따로 센다', () => {
  const over = hitLimit(2, 60_000);
  expect([over('a'), over('a'), over('a'), over('b')]).toEqual([false, false, true, false]);
});

it('dailyCap: 하루 max번까지만 true', () => {
  const ok = dailyCap(2);
  expect([ok(), ok(), ok()]).toEqual([true, true, false]);
});
