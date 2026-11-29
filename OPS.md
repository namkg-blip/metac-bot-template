# 운영 방법

작성 2026-11-29. 규칙 요약은 `RULES.md`, 본인 할 일은 `USER-STEPS.md`.

## 0. 현재 상태 (2026-11-29 21시 KST 기준, 다른 세션은 여기만 보고 점검)

| 항목 | 상태 |
|---|---|
| 포크 | https://github.com/namkg-blip/metac-bot-template (공개, 기본 브랜치 main = 로컬 `gatebot`) |
| 봇 | `WaypointRefiner-gatebot`(주, 상금 대상, 게이트 적용), `WaypointRefiner-gatebot-v2`(보조, 그림자) |
| Secrets | `METACULUS_TOKEN`, `METACULUS_TOKEN2`, `GEMINI_TOKEN`, `ASKNEWS_API_KEY` 입력됨(목록 화면으로 확인). OpenRouter 없음 |
| AskNews | 2026-11-29 사용자가 Metaculus 와 같은 이메일로 가입(환영 메일: 지갑에 15달러 API 크레딧). 같은 날 봇 제작자 무료 사용 신청 메일 발송(보낸편지함 확인), 승인 답장 대기. 같은 날 사용자가 API 키를 만들어 `ASKNEWS_API_KEY` Secret 에 입력함 |
| 참가 양식 | 첫 부분 제출 완료(크레딧 No) |
| 예약 실행 | **꺼짐** (`BOTS_ENABLED=false`). MiniBench·시즌 대회에 아직 한 건도 안 올림 |
| 시험 구역 | 6회 실행. 4회차에서 실제 예측+비공개 댓글 게시 확인(문항 43323, 봇 계정으로 확인). 5회차는 조사 실패로 0건(정상적으로 게시 안 함). 6회차(AskNews 키 입력 후, 실행 46258755778)는 10문항 x 봇 2개 = 20건 모두 `published=True`, 오류 줄 없음(로그로 확인). 조사 출처별 비율은 원장 산출물로 아직 확인 안 함 |
| 막힌 점 | 없음. 남은 관문은 인스펙션 2회전. AskNews 는 환영 크레딧으로 돌고 있으며 무료 사용 승인 답장은 대기 중(크레딧 소진 전에 확인) |
| 인스펙션 | 1회전 완료·시정 30건(`inspection/DECISIONS.md`). 2회전 묶음 작성됨(`inspection/r2/`), 평가자 미실행. MiniBench 켜기 전 2회전 필수 |
| 다음 할 일 | 1) 인스펙션 2회전 2) `BOTS_ENABLED=true` 로 MiniBench 가동 3) AskNews 승인 답장 확인 |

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

1. 조사 1회: AskNews 최신 뉴스(키가 있을 때 1콜) + Google News RSS 검색 머리기사(키 불필요, 최대 12건) + 검색 연결 LLM 메모(OpenRouter 키가 있거나 `RESEARCH_GROUNDED=true` 일 때만). Gemini 무료 등급은 Google 검색 연결을 막으므로(2026-11-29 진단 워크플로로 확인) 무료 경로의 근거는 AskNews 와 머리기사뿐이다. 검색 없이 쓴 LLM 메모는 인용 근거가 되면 안 되므로 쓰지 않는다. 두 봇이 같은 조사 결과를 쓴다.
2. 예측 표본 3개. 각 표본은 EVIDENCE(원문 인용) / BASE RATE / CRITERIA CHECK / REASONING / 최종 답 구조로 쓰게 한다.
3. 게이트 검사

| 게이트 | 검사 | anygate 대응 |
|---|---|---|
| G-NOFAB | EVIDENCE 의 인용문이 실제 조사 결과·문항 본문에 토큰 단위로 그대로 있는가(부호·%·통화 기호 포함). 한 단어·숫자·부호만 바뀌어도 날조로 본다. 말줄임표로 나눈 조각은 모두 일치해야 한다. 조사 결과에서 온 인용이 1개 이상 있어야 하고, 문항 문장만 인용하면 실패. 조사 글 자체가 세상 사실과 맞는지는 검사하지 않는다 | G-NOFAB |
| G-NOLOSS | 해결 기준·세부 조항의 날짜와 수치 기준(예: 2027-03-31, 4.25%, "at least 3")이 근거 글에 빠짐없이 다뤄졌는가. 시각·URL 숫자는 제외, 최종 답 줄의 숫자는 인정 안 함 | G-NOLOSS(--must) |
| G-BASE | `BASE RATE` 머리말 뒤에 숫자가 있는가 | 신규 |
| G-RANGE | 이진 1~99%, 다지선다 합계 1(오차 0.01)·선택지 이름 일치(틀리면 자동 정규화하지 않음), 숫자형 분위 감소 금지·닫힌 경계 안·201점 CDF 생성 가능 | G-TABLE 대응 |
| G-EMPTY | 인용문 밖에 ZZ%, XX, YYYY-MM-DD 같은 자리표시 잔존 | G-EMPTY |

4. 게이트 봇: 실패 표본은 게이트 지적을 붙여 **게시 전에 자동으로 1회** 다시 쓰게 한다. 그래도 실패하면 그 표본은 빼고 통과 표본만 집계한다(이진 중앙값, 다지선다 선택지 평균, 숫자형 CDF 중앙값: forecasting-tools 기본). 모든 표본이 실패하면 이진은 로그오즈 x0.8, 다지선다는 균등분포 20% 혼합으로 덜 극단적으로 만든다. 숫자형·날짜형은 조정하지 않는다(1회전에서 넓히기 버그 발견 후 삭제).
5. 비교 봇: 게이트를 그림자 모드로 돌려 결과만 기록하고 예측에는 손대지 않는다. 답을 아예 못 읽은 경우에만 형식 재시도 1회(게이트 봇과 같은 조건).
6. 게시 순서: **댓글(비공개) 먼저, 예측 나중**. 댓글이 실패하면 아무것도 올라가지 않고 다음 회차에 다시 한다. 게시 직전 마감까지 90초 미만이면 올리지 않는다.
7. 원장에 문항마다 한 줄. 공개 저장소라 예측값과 인용 문구는 적지 않는다(`final_prediction=hidden`).

안전 규칙(1회전 인스펙션 반영)
- 조사 글이 200자 미만(조사 전부 실패)이면 그 회차에 예측하지 않는다.
- API 응답에 이 봇의 예측 기록이 없으면(읽을 수 없으면) 건너뛴다. 원장에 게시 기록이 있어도 건너뛴다.
- 같은 문항이 3회 실패하면 더 시도하지 않는다. 지원하지 않는 유형(조건부)은 조사 전에 거른다.
- 실행마다 마감 이른 순으로 처리, 45분 넘으면 남은 문항은 다음 회차로.
- 실패가 하나라도 있으면 실행이 빨간색(exit 1)으로 끝난다.
- 실행 시작 때 두 토큰의 계정 이름을 확인한다(게이트 봇이 `-v2` 면 중단, 두 토큰이 같은 계정이면 중단, 사람 계정이면 중단).

사람 개입 금지 규칙과의 관계: 재시도는 게시 전 봇 코드가 자동으로 하는 단계다. 게시 뒤 같은 문항을 다시 돌리지 않는다(이미 예측한 문항은 건너뜀). 대회 문항 결과를 보고 코드를 고치지 않는다. 고칠 때는 닫힌 문항이나 시험 구역으로 시험한다.

## 2. 모델과 비용

### 모델 선택 (환경 변수)

| 상황 | 기본 모델 |
|---|---|
| `OPENROUTER_API_KEY` 있음(기증 크레딧) | `openrouter/openai/gpt-5.2`, 조사는 `:online` |
| `GEMINI_API_KEY` 만 있음(무료) | `gemini/gemini-3.5-flash-lite` 하나로 예측·파싱과 Google News 검색어 작성. 무료 등급은 Google 검색 연결이 막혀 있어 LLM 조사 메모는 끈다(조사는 AskNews + Google News 머리기사). 무료 등급 한도 분당 15회·하루 500회(2026-11-29 AI Studio 확인). `flash-latest` 별칭은 무료 한도 0, Flash 계열은 하루 20회라 쓰지 않음 |

`BOT_MODEL`, `BOT_RESEARCH_MODEL`, `BOT_PARSER_MODEL` 저장소 변수로 바꿀 수 있다. 크레딧을 받을 때 지원 모델 목록을 보고 정한다. **시즌 중 모델을 바꾸면 아래 변경 기록에 남긴다**(수상 시 봇 설명에 필요).

### 무료 한도 계산

- 시즌당 문항 추정: 봄 시즌 300~400(약 350) + MiniBench 약 9라운드 x 60 = 540 합계 **약 890문항**
- AskNews: 문항당 1콜(최신 뉴스만), 시즌 약 890콜. 무료 한도 시즌 4천·월 1천 안.
  - 기본 forecasting-tools 방식(최신 1 + 과거 5 = 6콜)은 시즌 약 5,300콜로 한도를 넘어서 쓰지 않는다(`RESEARCH_MODE=asknews_full` 로만 켜짐).
- Gemini 무료 등급: 문항당 LLM 호출 약 8회(Google News 검색어 작성 1, 게이트 봇 3 + 재시도 약 1, 비교 봇 3, 숫자 형식이 정규식으로 안 읽힐 때 파서 몇 회 추가). MiniBench 는 라운드 첫 며칠에 문항이 몰리므로 하루 최대 수십 문항 x 8회가 될 수 있다. 무료 등급의 하루 한도를 넘으면 그 회차는 실패하고 다음 회차(30분 뒤)에 다시 시도한다. 한도가 모자라면 비교 봇을 끄거나(`DISABLE_NOGATE_BOT=true`) `SAMPLES_PER_QUESTION=2` 로 줄인다.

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
| 켜기·끄기 | 저장소 변수 `BOTS_ENABLED` 가 정확히 `true` 일 때만 예약 실행. 다른 값·삭제는 모두 꺼짐 |
| 비교 봇만 끄기 | 저장소 변수 `DISABLE_NOGATE_BOT=true` |
| 시즌 대회 켜기 | `ENABLE_SEASONAL=true`, 봄 시즌 ID 발표 후 `SEASONAL_TOURNAMENT_ID` 지정 |
| Secret 이름 | 게이트 봇 `METACULUS_TOKEN`, 비교 봇 `METACULUS_TOKEN_NOGATE` 또는 `METACULUS_TOKEN2`, LLM `GEMINI_API_KEY` 또는 `GEMINI_TOKEN`(2026-11-29 사용자가 넣은 이름이 뒤쪽). 두 이름이 다 있으면 앞쪽이 우선 |
| 크레딧 키 반영 | Secret `OPENROUTER_API_KEY` 추가(자동으로 우선 사용). 잔액은 OpenRouter API `limit_remaining` |
| 시험 | Actions > "Test Bot" > Run workflow (봇 시험 구역, 채점 없음, 재예측 허용) |
| 로컬 시험 | `.tools/Scripts/uv run python -m pytest -q -p no:asyncio tests` (오프라인 39건) |
| 로컬 실행 | 기본값은 시험 구역. **대회 모드(`--mode minibench/tournament`)를 로컬에서 돌리지 않는다**(Actions 동시성 밖이라 중복 게시 위험). 대회 모드에서 `--dry-run` 은 거부된다(미리보기 금지 규칙) |

- GitHub 는 저장소에 60일간 활동이 없으면 예약 실행을 끈다. 원장 커밋이 활동으로 잡히지만, MiniBench 문항이 없는 기간이 길면 Actions 탭에서 다시 켠다.
- litellm 1.107.0 은 악성 버전이라 막아 두었다. 의존성을 갱신할 때 `uv.lock` 의 litellm 버전을 확인한다.

## 4. 게이트 유무 비교 방법

1. 두 봇이 같은 문항에 예측하면 `data/forecasts.csv` 에 `bot=gated`, `bot=ungated` 두 줄이 생긴다. 열: 표본 수, 첫 시도 통과 수, 재시도 통과 수, 탈락 수, 보수값 적용 여부, 탈락한 게이트 이름. 예측값은 공개 원장에 쓰지 않는다.
2. 매주 월요일 "Compare gated vs ungated" 가 판정 끝난 문항을 각 봇 토큰으로 조회해 `data/compare.csv` 를 만든다.
   - 점수: 주 지표는 spot baseline 점수(균등 예측 대비, 두 봇에 같은 기준). spot peer 는 참고로 따로 낸다. 보조 봇은 다른 봇의 peer 계산에서 빠지지만 자기 peer 점수에는 주 봇이 들어가 비대칭이기 때문이다. 플랫폼 점수가 없으면 이진·다지선다는 마지막 예측으로 로그 점수를 직접 계산한다.
   - 마지막 예측값은 판정 뒤 API 로 읽어 `compare.csv` 에 적는다. 그룹 문항은 하위 문항별로 대응한다. 시작 때 두 토큰의 계정을 확인한다.
3. `data/compare_summary.md`: 차이(게이트 - 무게이트)의 평균과 부트스트랩 95% 신뢰구간을 세 묶음으로 낸다.
   - 전체 / 게이트가 개입한 문항(재시도·탈락·보수값) / 개입 안 한 문항
   - 개입 여부는 게이트 봇의 표본으로만 정한다. 보조 봇은 독립 표본이라 그 묶음에도 그림자 탈락이 섞일 수 있으므로, 개입 안 한 문항의 차이는 "잡음 기준선"이 아니라 참고치로만 본다(2회전 지적).
   - 측정값에는 게이트 효과와 "게이트 봇만 재시도로 LLM 호출을 더 쓴다"는 계산량 차이가 섞여 있다. 보조 봇에 같은 수의 대조 재시도는 두지 않았다(무료 한도). 결과를 말할 때 이 한계를 함께 적는다.
   - 하루 한도가 바닥나면 나중에 도는 보조 봇이 주로 실패해 짝이 빠진다. 짝 잃은 문항 수를 요약에 함께 적어 편향 여부를 본다.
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
| 2026-11-29 | 인스펙션 1회전 시정 30건(`inspection/DECISIONS.md`): 댓글 먼저 게시, 예측 기록 못 읽으면 건너뜀, 조사 실패 시 예측 안 함, 빈 변수 기본값 처리, 실패 시 exit 1, 정지 스위치 fail closed, 게이트 인용 대조를 토큰열 일치로, 보수값 완화(이진 로그오즈 x0.8, 숫자형 조정 삭제), 원장에서 예측값 제외 | 상금 대상 대회 가동 전 점검 |
