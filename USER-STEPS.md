# 본인이 해야 하는 일 (한 번에 처리)

작성일 2026-11-29. 로그인·가입·인증·토큰·키는 본인이 직접 한다. Claude 는 토큰과 키를 읽거나 입력하지 않는다. 토큰·키는 채팅에 붙여 넣지 말고 GitHub Secrets 칸에만 넣는다.

1~5번(4번까지 키 넣기, Actions 는 켜지 않은 상태)이 끝나면 "봇 준비 끝, 포크 주소는 https://github.com/<아이디>/<저장소>" 라고 한 줄만 알려 주면 된다. 그다음(코드 올리기·시험 실행·MiniBench 가동)은 Claude 가 한다. 6번(AskNews)과 9번(크레딧)은 기다리는 시간이 있어 따로 진행해도 된다.

---

## 1. Metaculus 사람 계정 (5분)

1. https://www.metaculus.com 접속 > 오른쪽 위 **Sign up**
2. 이메일·사용자 이름·비밀번호 입력 > 가입 > 받은 메일의 인증 링크 클릭
   - 이 이메일로 상금 안내가 오므로 실제로 읽는 메일을 쓴다.
   - 사용자 이름은 공개된다. 실명을 원치 않으면 별칭을 쓴다.

## 2. 참가 양식 첫 부분 (필수, 3분)

1. https://forms.gle/aQdYMq9Pisrf1v7d8 열기
2. **첫 부분(필수 3문항)만** 작성하고 제출
   - 2026-11-29 기준 가을 시즌 LLM 크레딧 신청은 마감됐다. 주최 측이 크레딧 부분은 비워 달라고 공지했으므로 **둘째 부분(크레딧 신청)은 비운다.**
   - 봄 시즌 크레딧 창이 열리면 9번에서 다시 낸다.

## 3. 봇 2개 만들기 (순서 중요, 5분)

첫 봇이 상금 대상(주 봇), 두 번째부터는 자동으로 보조 봇(상금 비대상)이다. **게이트를 넣은 봇을 반드시 먼저 만든다.**

1. 로그인 > 오른쪽 위 사용자 이름 > **Settings** > **My Forecasting Bots** 탭
2. **Create Bot** > 이름 입력(예: `<별칭>-gatebot`) > 필요한 정보 입력 > 만들기
3. 나온 **API Key 를 복사**해 두고 바로 5번의 `METACULUS_TOKEN` 칸에 넣는다(메모장에 오래 두지 말 것).
4. 다시 **Create Bot** > 이름 입력(예: `<별칭>-gatebot-v2`, 보조 봇이라는 뜻) > 만들기
5. 그 API Key 는 5번의 `METACULUS_TOKEN_NOGATE` 칸에 넣는다.
   - 두 봇을 섞으면 비교가 거꾸로 된다. 첫 봇 = 게이트 있음, 두 번째 봇 = 게이트 없음.

## 4. 무료 LLM 키: Google AI Studio (3분, 결제 등록 안 함)

크레딧을 받기 전까지 무료로 돌리기 위한 키다.

1. https://aistudio.google.com/apikey 접속 > 구글 계정 로그인
2. **Create API key** > 키 복사 > 5번의 `GEMINI_API_KEY` 칸에 넣기
3. **결제(Billing) 연결은 하지 않는다.** 결제를 연결하지 않으면 무료 등급 한도 안에서만 돌고 요금이 나가지 않는다.
   - 무료 등급은 입력 내용이 Google 서비스 개선에 쓰일 수 있다는 약관이 있다. 보내는 내용은 공개 예측 문항과 뉴스뿐이라 개인정보는 없다.
   - 같은 페이지에서 무료 한도(분당·하루 요청 수)를 볼 수 있다. 한도가 낮으면 알려 달라. `LLM_RPM` 값을 낮춘다.

## 5. GitHub 포크와 Secrets (10분)

1. https://github.com/Metaculus/metac-bot-template 접속 > 오른쪽 위 **Fork** > **Create fork**
   - 포크는 **공개 저장소**가 된다. 게이트 코드도 공개된다. 공개(오픈소스) 봇은 크레딧 추가 지급에서 최대 2.5배를 받을 수 있다고 안내돼 있다(RULES.md 8항).
2. 포크 저장소 > **Settings** > 왼쪽 **Secrets and variables** > **Actions** > **New repository secret** 으로 아래를 하나씩 추가 (이름은 대문자 그대로)

| 이름 | 값 | 필수 |
|---|---|---|
| `METACULUS_TOKEN` | 3번의 첫 봇 키 | 필수 |
| `METACULUS_TOKEN_NOGATE` | 3번의 두 번째 봇 키 | 비교용 필수 |
| `GEMINI_API_KEY` | 4번 키 | 필수(크레딧 받기 전) |
| `ASKNEWS_API_KEY` | 6번 키 | 승인 후 추가 |
| `OPENROUTER_API_KEY` | 9번 크레딧 키 | 받으면 추가 |

3. **Actions 는 아직 켜지 않는다.** 포크 직후의 템플릿에는 20분마다 템플릿 봇으로 대회에 예측을 올리는 예약 실행이 들어 있다. 이게 먼저 돌면 첫 봇의 "문항당 1회" 예측이 게이트 없는 템플릿 봇으로 소진된다.
4. 포크 주소를 Claude 에게 알려 준다. Claude 가 이 PC 의 `side-income/metaculus-bot` 코드를 그 포크에 올린다(템플릿 예약 실행 파일은 이때 지워진다).
   - 올릴 때 GitHub 로그인 창(Git Credential Manager)이 브라우저에 뜨면 본인이 로그인·승인한다.
5. Claude 가 올렸다고 하면 그때 포크 저장소 > **Actions** 탭 > **I understand my workflows, go ahead and enable them** 클릭.

## 6. AskNews 무료 검색 등록 (본인 메일 발송)

1. https://my.asknews.app 에서 **3번 봇 만들 때 쓴 것과 같은 이메일**로 가입
2. 아래 메일을 본인 메일에서 contact@asknews.app 으로 보낸다(Discord 로 @freqai 에게 보내도 된다). 꺾쇠 부분만 채운다.

```
Subject: FutureEval bot maker - free AskNews access request

Hello,

I am entering the Metaculus FutureEval bot tournament and would like to request
the free AskNews access for registered bot makers.

Bot name: <첫 봇 이름>
AskNews registered email: <가입 이메일>
First and last name: <이름>
LinkedIn profile: <링크드인 주소>
Association: independent

Thank you.
```

3. 승인 메일을 받으면 https://my.asknews.app/en/settings/api-credentials 에서 API 키를 만들고 `ASKNEWS_API_KEY` Secret 으로 넣는다.
   - AskNews 는 시즌마다 다시 신청해야 한다(봄 시즌 시작 때 같은 메일 재발송).
   - 승인 전에도 봇은 Gemini 검색만으로 돈다.

## 7. (선택) 저장소 변수

포크 > Settings > Secrets and variables > Actions > **Variables** 탭. 기본값으로 충분하다. 바꿀 때만 쓴다.

| 이름 | 기본값 | 뜻 |
|---|---|---|
| `BOTS_ENABLED` | (없음 = 켜짐) | `false` 로 두면 예약 실행 일시 정지 |
| `ENABLE_SEASONAL` | `false` | `true` 면 시즌 대회도 예측 |
| `SEASONAL_TOURNAMENT_ID` | 가을 시즌 | 봄 시즌 ID 발표 후 지정 |
| `LLM_RPM` | `8` | 분당 LLM 호출 상한 |

## 8. 확인 방법 (봇이 돈 뒤)

Metaculus 로그인 > Settings > My Forecasting Bots > 봇 옆 **Switch to Bot Account** > Questions 페이지 왼쪽 **My Predictions** > 문항을 열어 그래프의 예측과 댓글 **Private** 탭의 근거 댓글 확인.

## 9. 봄 시즌 크레딧 신청 (2027년 1월 전, 창이 열리면)

- 주최 측 공지: 다음 시즌 시작 몇 주 전에 크레딧 신청을 다시 연다. Resources 페이지 댓글이나 Discord 공지를 본다.
- 열리면 참가 양식(https://forms.gle/aQdYMq9Pisrf1v7d8)의 **크레딧 부분**을 `CREDIT-APPLICATION-DRAFT.md` 초안으로 채워 제출한다.
- 키를 받으면 `OPENROUTER_API_KEY` Secret 으로 넣는다. 넣는 순간부터 봇이 OpenRouter 모델을 우선 쓴다.

## 10. 수상 시 (나중 일)

- 시즌 설문 제출(필수), 봇 설명 제출, Metaculus 직원 점검(코드 보여 주기, 새 문항으로 시연, 화상 또는 전화)은 본인이 한다. `OPS.md` 의 변경 기록이 봇 설명 자료가 된다.
- 회사 장비·계정·근무 시간으로 봇을 만들거나 돌리지 않는다(상업 봇으로 분류되면 상금 제외).
