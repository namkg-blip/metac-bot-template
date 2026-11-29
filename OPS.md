# 운영 방법

작성 2026-11-29. 규칙 요약은 `RULES.md`, 본인 할 일은 `USER-STEPS.md`.

## 1. 구조

```
main.py                 진입점. 게이트 봇(주) + 비교 봇(보조)을 한 번에 실행
gatebot/bot.py          GateBot (forecasting-tools ForecastBot 상속)
gatebot/gate.py         결정론 게이트 (LLM 없이 문자열·숫자 검사만)
gatebot/parse.py        최종 답 줄을 정규식으로 파싱 (실패 시에만 LLM 파서)
gatebot/fallback.py     전 표본 탈락 시 보수적 값
gatebot/ledger.py       문항별 CSV 원장
scripts/compare_gate.py 게이트 유무 점수 비교
tests/                  오프라인 시험 (네트워크·키 불필요)
.github/workflows/
  run_bots.yaml         매시 11분·41분 예약 실행(30분 간격), 원장 커밋
  test_bot.yaml         수동. 봇 시험 구역(채점 없음)에서 실행
  compare_gate.yaml     매주 월요일 비교 결과 커밋
  ci.yaml               push 마다 오프라인 시험
data/forecasts.csv      대회 예측 원장 (Actions 가 커밋)
data/compare.csv        게이트 유무 문항별 비교
data/compare_summary.md 비교 요약
```

### 문항 하나의 흐름

1. 조사 1회: AskNews 최신 뉴스(1콜) + 검색 연결 LLM 메모. 두 봇이 같은 조사 결과를 쓴다(조사 차이를 없애 게이트 효과만 비교).
2. 예측 표본 3개. 각 표본은 EVIDENCE(원문 인용) / BASE RATE / CRITERIA CHECK / REASONING / 최종 답 구조로 쓰게 한다.
3. 게이트 검사

| 게이트 | 검사 | anygate 대응 |
|---|---|---|
| G-NOFAB | EVIDENCE 의 인용문이 실제 조사 결과·문항 본문에 글자 그대로 있는가. 한 단어·숫자만 바뀌어도 날조로 본다. 말줄임표로 나눈 조각은 조각마다 일치해야 한다. 조사 결과가 있는데 인용이 0개면 실패 | G-NOFAB |
| G-NOLOSS | 해결 기준·세부 조항의 날짜와 수치 기준(예: 2027-03-31, 4.25%)이 근거 글에 빠짐없이 다뤄졌는가 | G-NOLOSS(--must) |
| G-BASE | `BASE RATE:` 줄에 숫자가 있는가 | 신규 |
| G-RANGE | 이진 1~99%, 다지선다 합계 1(오차 0.01)·선택지 이름 일치, 숫자형 분위 증가·닫힌 경계 안 | G-TABLE 대응 |
| G-EMPTY | ZZ%, XX, YYYY-MM-DD 같은 자리표시 잔존 | G-EMPTY |

4. 게이트 봇: 실패 표본은 게이트 지적을 붙여 **게시 전에 자동으로 1회** 다시 쓰게 한다. 그래도 실패하면 그 표본은 빼고 통과 표본의 중앙값을 낸다. 모든 표본이 실패하면 중앙값을 보수적으로 당긴다(이진: 50%와의 거리 60%만 유지, 다지선다: 균등분포 30% 섞기, 숫자형: 중앙값 기준 30% 넓히기).
5. 비교 봇: 게이트를 그림자 모드로 돌려 결과만 기록하고 예측에는 손대지 않는다(재시도 없음).
6. 댓글(비공개)에 근거 전문과 `# REVIEW GATE` 절(표본별 판정·집계 방식)을 붙여 게시. 원장에 한 줄 추가.

사람 개입 금지 규칙과의 관계: 재시도는 게시 전 봇 코드가 자동으로 하는 단계다. 게시 뒤 같은 문항을 다시 돌리지 않는다(이미 예측한 문항은 건너뜀). 대회 문항 결과를 보고 코드를 고치지 않는다. 고칠 때는 닫힌 문항이나 시험 구역으로 시험한다.

## 2. 모델과 비용

### 모델 선택 (환경 변수)

| 상황 | 기본 모델 |
|---|---|
| `OPENROUTER_API_KEY` 있음(기증 크레딧) | `openrouter/openai/gpt-5.2`, 조사는 `:online` |
| `GEMINI_API_KEY` 만 있음(무료) | `gemini/gemini-flash-latest`, 조사는 같은 모델 + Google 검색 연결, 파서는 `gemini-flash-lite-latest` |

`BOT_MODEL`, `BOT_RESEARCH_MODEL`, `BOT_PARSER_MODEL` 저장소 변수로 바꿀 수 있다. 크레딧을 받을 때 지원 모델 목록을 보고 정한다. **시즌 중 모델을 바꾸면 아래 변경 기록에 남긴다**(수상 시 봇 설명에 필요).

### 무료 한도 계산

- 시즌당 문항 추정: 봄 시즌 300~400(약 350) + MiniBench 약 9라운드 x 60 = 540 합계 **약 890문항**
- AskNews: 문항당 1콜(최신 뉴스만), 시즌 약 890콜. 무료 한도 시즌 4천·월 1천 안.
  - 기본 forecasting-tools 방식(최신 1 + 과거 5 = 6콜)은 시즌 약 5,300콜로 한도를 넘어서 쓰지 않는다(`RESEARCH_MODE=asknews_full` 로만 켜짐).
- Gemini 무료 등급: 문항당 LLM 호출 약 8회(조사 1, 게이트 봇 3 + 재시도 약 1, 비교 봇 3). MiniBench 는 라운드 첫 며칠에 문항이 몰리므로 하루 최대 수십 문항 x 8회가 될 수 있다. 무료 등급의 하루 한도를 넘으면 그 회차는 실패하고 다음 회차(30분 뒤)에 다시 시도한다. 한도가 모자라면 비교 봇을 끄거나(`DISABLE_NOGATE_BOT=true`) `SAMPLES_PER_QUESTION=2` 로 줄인다.

### 유료 모델 시즌 비용 추정 (승인 전 결제 안 함)

가정(계산 근거, 실측 아님): 조사 글 약 4천 토큰 + 지시문 약 2천, 합해서 표본 1회 입력 약 6천·출력 약 1천 토큰. 재시도 입력 약 7천. 두 봇 합계 문항당 입력 약 4만4천·출력 약 8천5백 토큰.

- 시즌 합계(두 봇): 입력 약 3,900만 토큰, 출력 약 760만 토큰. 주 봇만이면 약 60%.
- 비용 = 3,900만 x 입력 단가 + 760만 x 출력 단가 (+ 검색 연결 요금)

| 가정 단가(100만 토큰당 입력/출력) | 두 봇 시즌 비용 | 주 봇만 |
|---|---|---|
| 0.3 / 2.5 달러 (소형 모델 가정) | 약 31달러 | 약 19달러 |
| 3 / 15 달러 (최상위 모델 가정) | 약 231달러 | 약 139달러 |
| 5 / 25 달러 (최상위 모델 가정) | 약 385달러 | 약 231달러 |

- 표의 단가는 계산용 가정이며 특정 모델의 실제 가격이 아니다. 실제 단가는 OpenRouter 모델 페이지에서 확인한다.
- 주최 측 안내 범위(문항당 평균 0.10~3달러)로 보면 890문항 x 두 봇 = 약 180~5,300달러. 위 추정은 이 범위의 아래쪽이다.
- 크레딧을 못 받으면 무료 경로(Gemini + AskNews)로만 운영하고, 유료 전환은 사용자 승인 뒤에만 한다.

## 3. 일상 운영

| 할 일 | 방법 |
|---|---|
| 돌고 있는지 확인 | 포크 > Actions > "Forecast (gated + ungated bots)" 최근 실행이 초록색인지 |
| 예측 확인 | Metaculus > Settings > My Forecasting Bots > Switch to Bot Account > My Predictions |
| 원장 확인 | 포크의 `data/forecasts.csv` (ERROR 로 시작하는 `final_prediction` 은 실패) |
| 일시 정지 | 저장소 변수 `BOTS_ENABLED=false` |
| 시즌 대회 켜기 | `ENABLE_SEASONAL=true`, 봄 시즌 ID 발표 후 `SEASONAL_TOURNAMENT_ID` 지정 |
| 크레딧 키 반영 | Secret `OPENROUTER_API_KEY` 추가(자동으로 우선 사용). 잔액은 OpenRouter API `limit_remaining` |
| 시험 | Actions > "Test Bot" > Run workflow (봇 시험 구역, 채점 없음, 재예측 허용) |
| 로컬 시험 | `.tools/Scripts/uv run python -m pytest -q -p no:asyncio tests` |

- GitHub 는 저장소에 60일간 활동이 없으면 예약 실행을 끈다. 원장 커밋이 활동으로 잡히지만, MiniBench 문항이 없는 기간이 길면 Actions 탭에서 다시 켠다.
- litellm 1.107.0 은 악성 버전이라 막아 두었다. 의존성을 갱신할 때 `uv.lock` 의 litellm 버전을 확인한다.

## 4. 게이트 유무 비교 방법

1. 두 봇이 같은 문항에 예측하면 `data/forecasts.csv` 에 `bot=gated`, `bot=ungated` 두 줄이 생긴다. 열: 표본 수, 첫 시도 통과 수, 재시도 통과 수, 탈락 수, 보수값 적용 여부, 게이트 지적 요약, 최종 예측.
2. 매주 월요일 "Compare gated vs ungated" 가 판정 끝난 문항을 각 봇 토큰으로 조회해 `data/compare.csv` 를 만든다.
   - 점수: Metaculus 가 주는 봇별 점수(`spot_peer_score` 우선, 없으면 peer·baseline 순). 플랫폼 점수가 없으면 이진·다지선다는 마지막 예측으로 로그 점수를 직접 계산한다.
3. `data/compare_summary.md`: 차이(게이트 - 무게이트)의 평균과 부트스트랩 95% 신뢰구간을 세 묶음으로 낸다.
   - 전체 / 게이트가 개입한 문항(재시도·탈락·보수값) / 개입 안 한 문항
   - 개입 안 한 문항은 두 봇 차이가 표본 우연뿐이다. 그 묶음의 차이 크기가 잡음 수준의 기준이 된다.
   - 비교 봇의 그림자 판정(`ungated_shadow_findings`)으로 "게이트가 막았을 근거를 쓴 예측이 실제로 점수가 낮았는가"도 따로 볼 수 있다.
4. 주의: 보조 봇은 공개 리더보드에 안 보이고, 다른 봇의 peer 점수 계산에서도 빠진다. 보조 봇 순위는 그 봇으로 로그인해야 보인다. MiniBench 한 라운드(약 60문항)로는 차이를 단정하기 어렵다. 시즌 단위로 본다.

## 5. 리더보드

- MiniBench 현재 라운드: https://www.metaculus.com/tournament/minibench/ (지난 라운드 목록: https://www.metaculus.com/aib/minibench/)
- 가을 시즌: https://www.metaculus.com/tournament/fall-futureeval-2026/
- 봇 시험 구역(채점 없음): https://www.metaculus.com/tournament/bot-testing-area/
- 리더보드는 "advanced" 토글을 켜야 봇 정보가 다 보인다.

## 6. 변경 기록 (수상 시 봇 설명 자료)

| 날짜 | 변경 | 이유 |
|---|---|---|
| 2026-11-29 | 최초 구성: 템플릿 기반, 조사 공유, 표본 3개 중앙값, 결정론 게이트(NOFAB·NOLOSS·BASE·RANGE·EMPTY), 실패 시 1회 재시도, 전원 실패 시 보수값. 무료 경로 Gemini flash + AskNews 최신 뉴스 | 첫 가동 |
