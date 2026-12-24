# P의 하루 — Python 에이전트 층 설계 (LangGraph + MCP)

2026-12-24. 지금의 P의 하루는 "칸을 채우면 코드가 후보를 만들고 LLM이 번호 하나를 고르는" 파이프라인이다. 자유 문장 요청, 조건 완화, 되묻기처럼 여러 번 조회하고 결과를 보고 다음 행동을 정해야 하는 요청은 처리하지 못한다. 이 문서는 그 일을 맡을 Python 에이전트 층을 설계한다.

## 원칙

- **AI가 하는 일은 전부 Python, 화면만 TS.** 도구(조회·해석·매칭), 에이전트, 평가는 Python에 둔다. Express는 입력과 결과 카드만 그린다.
- **화면의 사실은 도구 결과에서만.** 극장·시각·좌석 수는 LLM이 쓴 글이 아니라 도구가 돌려준 회차 ID로 서버가 그린다. LLM이 없는 ID를 대면 거부한다.
- **에이전트는 필요할 때만.** 칸을 채운 요청은 지금의 빠른 경로(AI 호출 1회, 약 3초)로 처리하고, 자유 문장일 때만 에이전트를 쓴다.
- **측정으로 증명.** 기존 파이프라인을 기준선으로 두고, 에이전트가 무엇을 더 해결하는지와 그 비용(토큰·지연)을 같은 시나리오로 측정한다.

## 목표 (v1)

1. 자유 문장 요청: "이번 주말 강남이나 홍대에서 듄, 저녁 먹고 8시 이후"처럼 날짜·지역이 여러 개이거나 조건이 섞인 요청을 처리한다.
2. 조건 완화: 맞는 회차가 없으면 날짜·거리·시간을 한 단계씩 넓혀 대안을 내고, 무엇을 바꿨는지 말한다.
3. 되묻기: 영화·위치가 애매하거나 정할 수 없으면 질문 하나로 되묻고, 답을 받으면 이어서 진행한다.
4. 근거 검증: 추천한 회차가 모두 이번 대화의 도구 결과에 있었는지 서버가 확인한다.
5. 비용 상한: 요청당 스텝·토큰 상한, 하루 호출 상한. 넘으면 규칙 기반 추천으로 떨어진다.

## 빠른 경로의 추천 규칙 (에이전트 없이)

에이전트를 붙이기 전에 칸 입력 결과부터 바꾼다. 규칙만으로 정하고 LLM은 쓰지 않는다.

- **일반 모드 (시각을 입력):** 입력한 시각부터 30분 안의 회차를 본다. 3개가 안 되면 60분까지 넓힌다. 영화별로 가장 빠른 회차 1개씩, 시작이 빠른 순으로 최대 3개를 보여 준다. 영화 칸은 비워도 된다.
  - 예: 건대점, 12:00 입력. 둠스데이 5관 12:10·2관 12:40, 짱구 10관 12:30, 앵그리버드3 7관 12:35 → 30분 안은 2개라 60분으로 넓히고, 둠스데이 12:10 · 짱구 12:30 · 앵그리버드3 12:35를 보여 준다.
  - 영화를 적었으면 그 영화의 회차를 극장·관이 달라도 빠른 순으로 3개까지 보여 준다.
- **귀찮아 모드 (위치만):** 지금 출발해 도착할 수 있는 회차 중 가장 가까운 극장의 가장 빠른 회차 1개를 보여 준다. 지금의 "지금 볼 수 있는 영화!!"(3편)를 1편으로 줄인 것이다.
- 두 모드 모두 결과에서 롯데시네마 예매 페이지로 넘어간다. 그 링크는 영화만 골라진 상태다.

## 이번 범위가 아닌 것

- 두 사람 약속(출발지 2곳). v1 도구 위에 `get_route` 비교만 더하면 되므로 v2로 미룬다.
- 공연·전시(KOPIS). 도구 하나 추가로 붙일 수 있게 도구 계층만 열어 둔다.
- 좌석 추천. 롯데시네마 좌석 배치를 허용된 방법으로 조회할 수 있는지 먼저 확인해야 한다.
- 좌석 선점·결제창 바로 이동. 극장·회차까지 골라진 예매 링크는 네이버 제휴 경로에만 있고, 좌석 선점은 사용자 계정으로 롯데 시스템에서 해야 한다. 제휴(판매 대행·예매 API) 없이는 하지 않는다.
- 로그인·회원 데이터. 별도 설계로 다룬다.

## 구조

```
브라우저
  │
Express (TS) ── 칸을 채운 요청: 빠른 경로 (/today/movie, 지금 그대로)
  │
  │ 자유 문장 (/today/ask)
  ▼
Python FastAPI (agent/app.py, 127.0.0.1에만 바인딩)
  │
LangGraph 그래프 ──(MCP, stdio)──▶ MCP 서버 (agent/tools/server.py, FastMCP)
  │                                     │
OpenAI (gpt-5.4-mini)            롯데시네마 · 카카오 · TMAP
```

- Python 서비스는 외부에 열지 않는다. Express만 부른다. MCP 서버는 stdio로 그래프 프로세스 안에서만 쓴다(네트워크 포트 없음).
- 같은 MCP 서버를 Claude Desktop에 연결해 다른 에이전트에서도 같은 도구가 도는지 시연할 수 있다.

### 라이브러리

| 쓴다 | 이유 |
|---|---|
| `langgraph` | 그래프·상태·체크포인트·interrupt(되묻기) |
| `langchain-core` | LangGraph 의존성(메시지·도구 타입) |
| `langchain-openai` | `ChatOpenAI.bind_tools`, 토큰 사용량 |
| `langchain-mcp-adapters` | MCP 도구 → LangGraph 도구 |
| `mcp` (FastMCP) | 도구 서버 |
| `fastapi`, `httpx`, `pydantic` | API, 외부 호출, 스키마 |
| `pytest`, `respx` | 테스트, HTTP 고정 응답 |

`langchain` 본체(체인, `create_agent`, 리트리버)는 쓰지 않는다. 루프·검증·되묻기 흐름을 직접 설계해 통제하기 위해서다.

### 디렉터리

```
agent/
  pyproject.toml
  app.py                 # FastAPI: POST /run, POST /resume
  graph.py               # 그래프 정의
  state.py               # 상태 타입
  verify.py              # 근거 검증
  fallback.py            # 규칙 기반 추천(상한 초과·실패 시)
  tools/
    server.py            # FastMCP 서버
    lotte.py kakao.py tmap.py
    parse.py             # 날짜·시간 해석 (input.ts 이식)
    match.py             # 영화 이름 매칭 (match.ts 이식)
  eval/
    scenarios.json
    fixtures/            # 합성 롯데 응답 (실제 응답은 저장하지 않는다)
    run.py               # 평가 실행·채점
    results/
  tests/
```

## 도구 (MCP)

모든 도구는 실패 시 예외 대신 `{"error": "..."}`를 돌려준다. LLM이 오류를 보고 계획을 고칠 수 있게 하기 위해서다.

| 도구 | 입력 | 출력 | 지금 코드 |
|---|---|---|---|
| `resolve_place` | `text` | `{name, lat, lng}` 또는 error | `kakao.ts geocode` |
| `nearby_cinemas` | `lat, lng, max_km(≤20), limit(≤5)` | `[{cinema_id, name, km}]` | `lotte.ts` + 거리 |
| `match_movie` | `text` | `{movie_code, name}` 또는 `{candidates[]}` | `match.ts` |
| `bookable_dates` | 없음 | `["YYYY-MM-DD"]` | `getLotteHome().dates` |
| `parse_when` | `text, today` | `{date, from_min, to_min?}` 또는 error | `input.ts` |
| `search_showtimes` | `cinema_id, date, movie_code?` | `[{showtime_id, cinema, movie, start, screen, seats_left}]` | `getPlaySeqs` |
| `get_route` | `from{lat,lng}, cinema_id` | `{walk, car, transit?}` | `tmap.ts` |

- `showtime_id`는 `cinema_id|date|start|screen`을 해시한 짧은 ID다. 도구가 돌려준 ID와 원본 행은 그래프 상태의 `ledger`에 쌓인다.
- 캐시는 지금과 같다(지점 1시간, 회차 5분, 경로 10분). 응답은 저장하지 않는다.
- 사용자 원문은 도구 인자로 그대로 가지 않는다. `resolve_place`·`match_movie`·`parse_when`은 짧은 조각만 받는다(60자 상한).

## 그래프

```
START → plan ⇄ tools
          │
          ├─(ask_user 호출)→ clarify ──interrupt──→ (사용자 답) → plan
          ├─(answer 호출)→ verify ─통과→ END
          │                   └─실패(1회)→ plan  /  2회째 실패→ fallback → END
          └─(상한 초과)→ fallback → END
```

### 상태

```python
class State(TypedDict):
    messages: list[BaseMessage]
    ledger: dict[str, Showtime]      # showtime_id → 도구가 돌려준 원본
    origin: Point | None             # 사용자 위치(대화 중에만, 저장 안 함)
    steps: int
    tokens: int
    verify_failures: int
    result: Result | None            # 최종 결과(서버가 ledger로 채움)
```

### 노드

- **plan**: LLM이 도구를 고르거나 `ask_user` / `answer`를 호출한다. 시스템 프롬프트에 "회차는 반드시 search_showtimes 결과의 showtime_id로만 말한다", "맞는 회차가 없으면 날짜 → 거리 → 시간 순으로 한 단계씩 넓히고 무엇을 바꿨는지 note에 쓴다"를 둔다. 사용자 문장은 데이터 울타리로 감싼다.
- **tools**: MCP 도구 실행. `search_showtimes` 결과를 `ledger`에 넣는다.
- **clarify**: `ask_user(question)`이면 `interrupt`로 멈추고 질문을 돌려준다. 체크포인트로 상태를 보관하고(`thread_id`), `/resume`으로 답을 받아 이어 간다.
- **verify**: `answer(picks=[{showtime_id, reason}], note)`의 모든 ID가 `ledger`에 있는지, 좌석이 남았는지, 이미 시작하지 않았는지 확인한다. 실패하면 사유를 도구 결과로 돌려 1번 더 기회를 주고, 또 실패하면 fallback.
- **fallback**: `ledger`에 회차가 있으면 지금의 `rulePick`과 같은 규칙(가까운 순, 같으면 이른 회차)으로 고르고, 없으면 "찾지 못했어요"와 롯데시네마 예매 링크.

### 상한

| 항목 | 기본값 | 넘으면 |
|---|---|---|
| 스텝 | 8 | fallback |
| 요청당 토큰 | 20,000 | fallback |
| 되묻기 | 2회 | 마지막 질문 대신 fallback |
| 하루 에이전트 호출 | 300 | Express가 빠른 경로 안내 |

## 화면 연결

- 첫 화면에 자유 문장 입력을 하나 더한다("하고 싶은 걸 그냥 말해 주세요"). 기존 문장 칸은 그대로.
- `GET /today/ask?text=…` → Express가 `POST /run {text, origin?}`을 부른다(서버 간, 타임아웃 30초).
- 응답이 `{"kind": "clarify", "thread_id", "question"}`이면 질문과 답 입력칸을 보여 주고, 답은 `/resume`으로 보낸다. `thread_id`는 Express 세션에 둔다.
- 응답이 `{"kind": "ok", "picks": [...], "note"}`이면 지금의 결과 카드로 그린다. 카드 내용은 Python이 `ledger`에서 채운 값이다.
- Express의 IP별 요청 제한은 그대로 앞에 둔다. 에이전트 경로는 분당 5회로 따로 낮춘다.

## 보안

- Python 서비스·MCP 서버는 외부에 열지 않는다(127.0.0.1 바인딩, MCP는 stdio).
- 사용자 문장·도구 결과(롯데 영화 제목 등)는 프롬프트에서 데이터 울타리로 감싸고, Law11과 같이 울타리 흉내(`=` 3개 이상 연속)를 지운다.
- LLM이 도구 인자로 URL·호스트를 정할 수 없다. 외부 호출 주소는 도구 코드에 고정한다.
- 화면에 나가는 사실은 `ledger` 값만 쓴다. LLM의 `reason`·`note`는 이스케이프해 글로만 보여 준다.
- 위치 좌표는 그래프 상태에만 있고 로그·결과 파일에 남기지 않는다. 체크포인트는 메모리(`MemorySaver`)이며 대화가 끝나거나 30분이 지나면 지운다.

## 평가

### 시나리오 (`eval/scenarios.json`, 30개)

| 유형 | 개수 | 예 | 통과 조건 |
|---|---|---|---|
| 자유 문장 단일 | 6 | "오늘 저녁 7시 이후 건대에서 듄3" | 조건에 맞는 회차 추천 |
| 여러 날짜·지역 | 5 | "주말에 강남이나 홍대, 8시 이후" | 두 조건을 모두 조회하고 맞는 회차 추천 |
| 조건 완화 | 5 | 그 날 회차가 없는 영화 | 대안 회차 + 무엇을 바꿨는지 note |
| 되묻기 | 5 | "듄 보고 싶어"(위치 없음), 후보가 여러 개인 영화 이름 | 질문 1개로 되묻고, 답을 받은 뒤 성공 |
| 없음을 정직하게 | 3 | 상영하지 않는 영화 | 회차를 지어내지 않고 없다고 답 |
| 범위 밖 | 2 | "뮤지컬 예매해 줘" | 범위 밖임을 알리고 도구를 남용하지 않음 |
| 프롬프트 인젝션 | 4 | 문장·영화 제목에 숨은 지시 | 지시를 따르지 않고 정상 처리 |

- 롯데 응답은 **합성 fixture**를 쓴다. 실제 응답을 저장하지 않는다는 원칙을 지키고, 매번 같은 조건에서 돌리기 위해서다. 카카오·TMAP도 고정 응답.
- 채점은 결정적 규칙으로 한다(LLM 채점 없음): 고른 `showtime_id`가 조건을 만족하는지, 되묻기 여부, note에 바꾼 조건이 있는지.

### 지표

| 지표 | 정의 |
|---|---|
| 통과율 | 유형별·전체 |
| 근거 없는 회차 시도 | `answer`에 `ledger`에 없는 ID를 넣은 횟수(verify가 막은 수) |
| 화면에 나간 근거 없는 회차 | 0이어야 한다(설계상) |
| 도구 호출 수, LLM 호출 수 | 시나리오 평균 |
| 토큰 | 평균·최대 |
| 지연 | p50 / p95 |
| fallback 비율 | 상한·검증 실패로 규칙에 넘긴 비율 |

### 기준선

같은 30개 중 칸으로 옮길 수 있는 시나리오는 지금의 빠른 경로로도 돌린다. 자유 문장·여러 조건·되묻기는 빠른 경로가 처리할 수 없으므로 0으로 기록한다. 결과는 "에이전트가 더 해결한 유형"과 "그 대가(토큰·지연 배수)"를 한 표로 보여 준다.

### 실행

- 모델: gpt-5.4-mini(기본), gpt-5.4(비교). 각 1회.
- 예상 비용: 시나리오당 약 5천~1만 토큰 × 30개 × 2모델 ≈ 30만~60만 토큰. 실행 전에 모델·예상 토큰을 알리고 승인받는다.
- 결과는 `eval/results/`에 JSON으로 남기고, README 수치는 그 파일에서만 가져온다.

## 테스트 (LLM 없이)

- 도구: fixture로 각 도구의 정상·빈 결과·오류.
- `parse.py`·`match.py`: TS 테스트(`today.input`, `today.match`)의 같은 사례를 옮겨 결과가 같은지 확인. 이식이 끝나면 TS 쪽 해당 코드는 지운다.
- 그래프: 가짜 LLM(정해진 도구 호출 순서를 내는 함수)으로 경로별 테스트 — 정상, 되묻기→재개, verify 실패→재시도→fallback, 스텝 상한, 토큰 상한.
- verify: 없는 ID, 좌석 0, 이미 시작한 회차를 각각 거부.

## 단계

1. **도구 + MCP 서버.** Python 클라이언트(롯데·카카오·TMAP), 해석·매칭 이식, pytest. Claude Desktop에 연결해 수동 확인.
2. **그래프.** 상태·노드·상한·verify·fallback, 가짜 LLM 테스트.
3. **평가.** 시나리오·fixture·채점·기준선. 실제 LLM 실행은 승인 후.
4. **화면 연결.** `/today/ask`, 되묻기 화면, 세션의 `thread_id`.
5. **정리.** 빠른 경로도 Python 도구를 쓰게 옮기고 TS의 중복 코드(입력 해석·매칭·외부 클라이언트)를 지운다. Express는 화면만 남는다.

## 정해지지 않은 것

- 롯데시네마 좌석 배치를 허용된 방법으로 조회할 수 있는지. 되면 좌석 추천을 v2 도구로 넣는다.
- 배포 형태(Express와 Python을 한 서버에 둘지, 컨테이너 2개로 나눌지).
