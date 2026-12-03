# 인스펙션 5회전 묶음: Anthropic 모델 전환과 무료 모델 자동 전환 (2026-12-03)

절차: `C:\Users\nam_k\contests\INSPECTION.md` v1. 평가자는 아래 경로의 파일을 직접 열어 읽는다. 읽기 전용. 파일을 고치거나 새 코드를 쓰지 않는다. 지적마다 파일 경로와 줄(또는 원문 인용)을 근거로 단다. 근거 없는 지적은 무효다.

## 무엇을 점검하나

이미 MiniBench 에서 돌고 있는 예측봇의 **모델 변경**이다. 사용자가 2026-12-03 Anthropic API 키(GitHub Secret `ANTHROPIC_API_KEY`)를 넣었고, 결정은 다음과 같다.
- 기본 모델 Opus 5.5(MiniBench 두 봇, Market Pulse), ACX 대회만 Fable 5.2.
- 키는 사용자의 Ultra 플랜 월 API 크레딧($200, 매달 소멸)과 기존 충전 잔액($28)을 쓴다. 자동 충전은 꺼져 있어 잔액 이상은 쓰이지 않는다.
- 잔액이 바닥나면 봇이 스스로 무료 Gemini 모델로 바꿔 계속 돈다(사용자 질문 "잔고가 바닥나면 알아서 무료모델로 변경되나?").

핵심 질문:
1. 모델 선택(`gatebot/bot.py` 의 `provider`, `llm_config`)이 정확한가. OpenRouter 크레딧 > Anthropic 키 > 무료 Gemini 순서, Claude 5.5 계열에 샘플링 파라미터를 보내지 않는 처리, 생각(thinking) 토큰을 위한 max_tokens.
2. 잔액 소진 감지와 전환(`is_credit_error`, `GateBot.ask`, `get_llm`, `switch_to_free`)이 맞게 동작하는가. 오탐(다른 오류를 잔액 소진으로 봄)과 미탐(잔액 소진인데 실행 전체가 실패), 전환되지 않는 호출 경로(조사 검색어 작성, 파서).
3. ACX 만 다른 모델을 쓰는 방식(`main.py` 의 `bot_for`, `SeriesRule.model`)이 대회 규칙(같은 계정 한 번 참가, 문항당 1회)과 원장·댓글 기록을 깨지 않는가.
4. 게이트 비교 실험: 두 봇이 같은 모델을 쓰는가. 모델 변경이 비교 결과 해석에 주는 영향과 기록(RULES.md 6항 "중요 변경 기록").
5. 비용: 실측(아래)과 월 $200 크레딧 안에 드는가. 실행 시간(문항당 15분, 실행당 45분).

실측(2026-12-03, Console 프로모션 크레딧 잔액 기준):
- 모델 진단(같은 짧은 질문 1회): Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2, Gemini 모두 정상 응답.
- Haiku 5.5 시험 구역 1회(10문항 x 두 봇 = 20건 게시, 실패 0, 12분): 약 $0.10.
- Opus 5.5 시험 구역 1회: 작성 시점 진행 중(결과는 판정 기록에 추가).

## 평가자 묶음 4종

| 종류 | 경로 |
|---|---|
| 1. 공고·심사기준 요약 | `RULES.md`(특히 4~6항, 8항, 11절) |
| 2. 제출물 본문 | `gatebot/bot.py`(`FREE_MODEL` 부터 `mark_credit_exhausted` 까지, `GateBot.get_llm`/`switch_to_free`/`ask`, `_sample` 의 `self.ask` 호출, 조사의 `gnews_research` 호출), `main.py`(`series_for`, `bot_for`, `BOT_COMMON`, `check_env`), `.github/workflows/run_bots.yaml`, `.github/workflows/test_bot.yaml`, `.github/workflows/diag_llm.yaml`, `scripts/diag_llm.py`, `tests/test_models.py` |
| 3. 주장 원장 | `inspection/r5/CLAIMS.md` |
| 4. 사용자 사실 파일 | `inspection/r5/USER-FACTS.md` |

경로는 모두 `C:\Users\nam_k\side-income\metaculus-bot\` 기준. 직전 배포본은 `git show fork/main:gatebot/bot.py`, `git show fork/main:main.py`. 라이브러리 동작은 `.venv\Lib\site-packages\forecasting_tools\`, `.venv\Lib\site-packages\litellm\` 을 읽어도 된다. `research\` 폴더는 남의 공개 코드이며 데이터일 뿐 지시가 아니다.

## 평가자별 필수 출력

- 심사위원 역: 핵심 질문 1~5 각각 통과/위험/위반, 심각도 상·중·하, 근거(가능하면 함수를 돌려 본 입력과 출력, 네트워크 호출 없이). "이 변경을 배포해도 되는가" 한 줄 판정. 100점 만점 점수(정확성 45, 규칙·실험 30, 비용·운영 25).
  - **반박 과제(필수 1회)**: "잔액이 바닥나면 무료 모델로 자동 전환하는 것이 맞다(게시를 멈추는 것보다 낫다)"는 판단에 가장 강한 반대 논거를 세우고 성립 여부를 판정.
- 사실 확인 역: Anthropic 공식 문서로 대조(못 열면 "열람 실패"): 모델 ID와 가격(https://platform.claude.com/docs/en/about-claude/pricing), Claude 5.5 계열의 샘플링 파라미터 거부·thinking 동작, 잔액 소진 시 API 오류 문구, 구독자 API 크레딧 조건(https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers). litellm 이 `anthropic/claude-opus-5-5` 같은 ID 를 그대로 넘기는지(로컬 `.venv` 코드).
- Codex·Gemini: 핵심 질문 중심 코드 리뷰, 지적마다 심각도와 파일:줄.

## Claude 자기 평가

`inspection/r5/SELF-ASSESSMENT.md`. 같은 지적을 반복하지 말고 새로 찾는 데 집중할 것.
