import { Llm, ToolSpec } from '../agent/types';

// 코드가 실제 데이터로 만든 후보. AI는 이 중 번호 하나와 이유만 고른다.
export type Candidate = { place: string; km: number; start: string; seatsLeft: number; totalSeats: number };
export type Pick = { index: number; reason: string; by: 'ai' | 'rule'; usage?: { input: number; output: number } };

const PICK_TOOL: ToolSpec = {
  type: 'function',
  function: {
    name: 'pick',
    description: '후보 중 하나를 고른다.',
    parameters: {
      type: 'object',
      properties: {
        index: { type: 'integer', description: '고른 후보 번호' },
        reason: { type: 'string', description: '고른 이유 한두 문장. 존댓말.' },
      },
      required: ['index', 'reason'],
    },
  },
};

const SYSTEM = `당신은 오늘 영화를 보려는 사람에게 극장과 회차 하나를 골라 주는 도우미입니다.
후보 목록에서 하나만 고르세요. 가까움, 시작 시각이 원하는 시간에 맞는지, 남은 좌석을 함께 봅니다.
이유는 한두 문장 존댓말로 씁니다. 극장 이름, 시각, 거리, 좌석 수 같은 숫자는 이유에 쓰지 마세요. 화면이 따로 보여 줍니다.
반드시 pick 도구로 답하세요.`;

// 규칙: 가까운 순, 같으면 이른 회차.
export function rulePick(cs: Candidate[]): Pick {
  let best = 0;
  cs.forEach((c, i) => {
    const b = cs[best];
    if (c.km < b.km - 0.05 || (Math.abs(c.km - b.km) <= 0.05 && c.start < b.start)) best = i;
  });
  return { index: best, reason: '가장 가까운 극장의 가장 이른 회차예요.', by: 'rule' };
}

export async function pickBest(cs: Candidate[], wish: string, llm?: Llm): Promise<Pick> {
  if (cs.length === 0) throw new Error('후보가 없습니다.');
  if (!llm || cs.length === 1) return rulePick(cs);
  const list = cs
    .map((c, i) => `${i}. ${c.place} · ${c.km.toFixed(1)}km · ${c.start} 시작 · 남은 좌석 ${c.seatsLeft}/${c.totalSeats}`)
    .join('\n');
  try {
    const r = await llm(
      [
        { role: 'system', content: SYSTEM },
        { role: 'user', content: `원하는 것: ${wish}\n\n후보:\n${list}` },
      ],
      [PICK_TOOL]
    );
    const args = r.toolCalls.find((c) => c.name === 'pick')?.args;
    const index = Number(args?.index);
    const reason = typeof args?.reason === 'string' ? args.reason.trim() : '';
    if (!Number.isInteger(index) || index < 0 || index >= cs.length || !reason) return rulePick(cs);
    return { index, reason, by: 'ai', usage: r.usage };
  } catch {
    // 크레딧 부족·네트워크 오류도 화면은 멈추지 않는다.
    return rulePick(cs);
  }
}
