import { pickBest, Candidate } from '../src/today/pick';
import { Llm } from '../src/agent/types';

const CS: Candidate[] = [
  { place: '먼 곳', km: 3.2, start: '19:00', seatsLeft: 50, totalSeats: 100 },
  { place: '가까운 곳', km: 0.4, start: '20:10', seatsLeft: 30, totalSeats: 100 },
  { place: '가까운 곳', km: 0.4, start: '19:30', seatsLeft: 2, totalSeats: 100 },
];

const reply = (args: any): Llm => async () => ({
  text: null,
  toolCalls: [{ id: '1', name: 'pick', args }],
  usage: { input: 300, output: 40 },
});

describe('pickBest', () => {
  it('LLM이 없으면 가까운 순, 같으면 이른 회차', async () => {
    expect(await pickBest(CS, '저녁 7시 이후')).toMatchObject({ index: 2, by: 'rule' });
  });

  it('LLM이 정상 답하면 그 번호와 이유', async () => {
    const r = await pickBest(CS, '저녁 7시 이후', reply({ index: 1, reason: '좌석이 넉넉해요.' }));
    expect(r).toEqual({ index: 1, reason: '좌석이 넉넉해요.', by: 'ai', usage: { input: 300, output: 40 } });
  });

  it.each([
    ['범위 밖 번호', reply({ index: 9, reason: 'x' })],
    ['이유 없음', reply({ index: 1 })],
    ['도구 안 씀', (async () => ({ text: '1번', toolCalls: [], usage: { input: 0, output: 0 } })) as Llm],
    ['예외', (async () => { throw new Error('insufficient_quota'); }) as Llm],
  ])('%s → 규칙', async (_n, llm) => {
    expect(await pickBest(CS, '저녁 7시 이후', llm)).toMatchObject({ index: 2, by: 'rule' });
  });
});
