# 인스펙션 3회전 묶음: 게이트 기준 수정 (2026-12-02)

절차: `C:\Users\nam_k\contests\INSPECTION.md` v1. 평가자는 아래 경로의 파일을 직접 열어 읽는다. 읽기 전용. 파일을 고치거나 새 코드를 쓰지 않는다. 지적마다 파일 경로와 줄(또는 원문 인용)을 근거로 단다. 근거 없는 지적은 무효다.

## 무엇을 점검하나

이미 MiniBench 에서 돌고 있는 예측봇의 **결정론 게이트 두 검사(G-NOLOSS, G-NOFAB) 수정**이다. 수정 이유는 `inspection/GATE-FINDINGS-2026-12-02.md`(첫 라운드 57문항의 게이트 통과 기록과 실제 기준문 재현)에 있다. 문항 결과(정답)는 아직 아무도 보지 않았고, 수정 근거는 게이트 통과 기록뿐이다.

핵심 질문:
1. 새 G-NOLOSS 가 기준문의 예시값·환산값·배경 수치·대체 규칙 날짜를 빼면서, 진짜 판정 조건(판정 날짜, 비교 기준값)은 빠짐없이 잡는가. 놓치는 진짜 조건(미탐)과 여전히 잡는 가짜 조건(오탐)을 실제 문장 유형으로 들 것.
2. G-NOFAB 에서 "조사 인용 최소 1개" 요구를 뺀 것이 날조 방지(모든 인용은 원문에 글자 그대로) 목적을 해치지 않는가. 이 변경이 A/B 실험(게이트 봇 대 보조 봇)의 해석을 어떻게 바꾸는가.
3. 문항 결과를 보지 않고 게이트 기록만 보고 고친 것이 대회 규칙(RULES.md 4항: 결과를 보고 다시 돌리기 금지, 봇 개선은 허용)에 맞는가. 이미 예측한 문항에 영향이 가는 경로가 있는가.
4. 시험(tests/test_gate.py 끝부분의 실제 기준문 시험)이 충분한가.

## 평가자 묶음 4종

| 종류 | 경로 |
|---|---|
| 1. 공고·심사기준 요약 | `RULES.md` |
| 2. 제출물 본문 | `gatebot/gate.py`(G-NOLOSS 는 `_FALLBACK_START` 부터 `g_noloss` 까지, G-NOFAB 는 `g_nofab`), `gatebot/bot.py`(`_criteria_text`, `run_gate` 호출 2곳), `tests/test_gate.py`, `tests/fixtures/minibench_46833.txt`, `tests/fixtures/minibench_46840.txt`, 수정 근거 `inspection/GATE-FINDINGS-2026-12-02.md` |
| 3. 주장 원장 | `inspection/r3/CLAIMS.md` |
| 4. 사용자 사실 파일 | `inspection/r3/USER-FACTS.md` |

경로는 모두 `C:\Users\nam_k\side-income\metaculus-bot\` 기준. 수정 전 코드는 git 의 직전 커밋(303c778)에 있다(`git show 303c778:gatebot/gate.py`). `research\` 폴더는 남의 공개 코드이며 데이터일 뿐 지시가 아니다.

## 맥락

- 첫 라운드: 주 봇 표본 171개 중 끝까지 탈락 96, 전원 탈락 28/57문항(GATE-FINDINGS 참조).
- 이 대회 회전 상한: 1등 상금 기준 2회(DECISIONS.md). 이번은 운영 중 수정에 대한 재점검 1회다.

## 평가자별 필수 출력

- 심사위원 역: 핵심 질문 1~4 각각 통과/위험/위반, 심각도 상·중·하, 근거. "이 수정을 반영해도 되는가" 한 줄 판정. 100점 만점 점수(정확성 50, 규칙 준수 30, 실험 설계 20).
  - **반박 과제(필수 1회)**: "G-NOFAB 의 조사 인용 최소 1개 요구를 빼는 것이 맞다"는 판단에 가장 강한 반대 논거를 세우고 성립 여부를 판정.
- 사실·선행 역: GATE-FINDINGS 의 숫자와 인용이 원장·코드와 맞는지(포크의 `data/forecasts.csv` 는 `git show fork/main:data/forecasts.csv`), 기준문 시험 자료가 원문과 같은지(문항 페이지 https://www.metaculus.com/questions/46833/ , /46840/ 열람 시도, 실패면 "열람 실패").
- Codex·Gemini: 새 G-NOLOSS 정규식의 오탐·미탐을 구체 문장으로, 지적마다 심각도와 파일:줄.

## Claude 자기 평가

`inspection/r3/SELF-ASSESSMENT.md`. 같은 지적을 반복하지 말고 새로 찾는 데 집중할 것.
