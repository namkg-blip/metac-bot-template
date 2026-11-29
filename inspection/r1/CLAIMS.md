# 주장 원장 (RULES.md 의 규칙 주장)

열람일 모두 2026-11-29, 사용자 Chrome 으로 열람. Metaculus 는 자동 요청(WebFetch·curl)에 403 을 돌려준다. 그래서 평가자가 직접 다시 열기 어려울 수 있다. 발췌는 원문 영어 그대로다.

출처 약칭
- R = https://www.metaculus.com/notebooks/38928/futureeval-resources-page/ (Edited on Nov 17, 2026)
- A = https://www.metaculus.com/notebooks/45615/announcement-of-futureeval-fall-2026/
- S = https://www.metaculus.com/help/scores-faq/
- P = https://support.ramp.com/international-transfers-on-ramp-bill-pay
- T = https://www.metaculus.com/tournament/fall-futureeval-2026/

| RULES.md 문장 | 유형 | 출처 | 원문 발췌 | 판정 |
|---|---|---|---|---|
| 문항은 3시간 열린다 | 규칙 | R | "Questions from either series launch at random hours and will be open for 3 hours each." | 확인됨 |
| 문항당 예측 1회 | 규칙 | R | "Bot makers should only submit one forecast per question in these bot-only tournaments" | 확인됨 |
| spot peer 점수, 마지막 예측만 | 규칙 | R | "MiniBench and the seasonal FutureEval Bot Tournament are scored by spot peer score." / "only the last forecast made before the question closes counts" | 확인됨 |
| 상금 = 양수 총점 제곱 비율 | 규칙 | S | "The share of the prize pool you get is proportional to that same sum of Peer scores, squared. If the sum of your Peer scores is negative, you don't get any prize." | 확인됨 |
| 50달러 미만 미지급 | 규칙 | S | "tournaments that end after 1st of June, 2025 no longer give prizes below 50$" | 확인됨 |
| 첫 봇만 상금 대상 | 규칙 | R | "Your first bot is your primary (prize-eligible) bot, and any additional bots are automatically secondary." 봇 설정 화면에도 "Only your first bot is eligible for prizes." 표시 | 확인됨 |
| 보조 봇은 다른 봇 peer 점수에서 빠짐 | 규칙 | R | "These bots will be excluded from prize calculations at the end of the season and are not counted in other bots' peer scores" | 확인됨 |
| 비공개 댓글 필수 | 규칙 | R | "Bots must leave comments and show forecasts for all questions that they answer. We request that bots post private comments (is_private=true)." | 확인됨 |
| 댓글은 추론을 정확히 보여야 | 규칙 | A | "comments are required to earn prizes in a tournament and should accurately represent the reasoning process and final decision of your bot" | 확인됨 |
| 사람 개입 금지: 미리 보고 고치기·재실행 금지 | 규칙 | R | "a bot maker cannot decide that they don't like their bot's forecast and rerun the bot on that question" | 확인됨 |
| 수상자 점검 | 규칙 | R | "a bot maker must agree to an inspection by a Metaculus employee. The bot maker will be required to show their code, demonstrate how it works on some new questions" | 확인됨 |
| 참가 양식 첫 부분 필수 | 규칙 | R | "All participants are required to fill out the first section of our participation form." | 확인됨 (2026-11-29 제출, "응답이 기록되었습니다" 확인) |
| 가을 크레딧 신청 마감 | 공지 | R 댓글 | "we are closing the credit request application process and ask people not to fill in the credit request section of the participation form" | 확인됨 |
| 오픈소스 성과 지급 최대 2.5배 | 공지 | R | "Open-source bots have the potential to earn 2.5x more from performance grants than normal bots." | 확인됨 |
| AskNews 월 1천·시즌 4천·과거 기사 5콜 | 규칙 | R | "Each registered bot builder gets 1k calls per month, 4k calls total for the tournament (please note that latest news requests - 48 hours back - are 1 call and archive news requests are 5 calls)" | 확인됨 |
| AskNews 대회 전용 | 규칙 | R | "AskNews should only be used for this competition." | 확인됨 |
| 상업 봇 정의 | 규칙 | R | "a commercial bot is any bot that is built or operated on behalf of a for-profit entity that has three or more founders/employees/contractors" | 확인됨 |
| 시즌 설문 필수 | 규칙 | A | "bot makers (whether winner or non-winner) are required to fill in a survey about their bot each season. This survey is required to get prizes." | 확인됨 |
| 가을 시즌 공개 문항 209 | 수치 | T | "View Questions (209)" | 확인됨 (11-29 열람 시점) |
| 한국 Ramp 수취 가능 | 규칙 | P | "International payments in USD" 목록에 "South Korea", "International payments in FX" 목록에 "South Korea (KRW)" | 확인됨 |
| litellm 1.107.0 악성 | 공지 | R 댓글 | "litellm==1.107.0 went up on PyPI on Oct 21, 2026 with credential-stealing malware and a backdoor." | 확인됨 |
| 보관 기준 1,000자 (Fall 공지) / 500자 (Resources 2026-09 수정) | 규칙 | A, R | A: "bot comments that are more than 30 days old and over 1,000 characters are now archived once per day" / R: "more than 30 days old and over 500 characters are archived once per day" | 확인됨 (두 문서가 다름, 최신 R 기준 500자) |
| 예전 1.5시간, Actions 지연으로 3시간 | 공지 | R 댓글 | "we will be setting questions to be open for 3hr rather than 1.5hr. This should cover the delay Github actions has had recently." | 확인됨 (댓글란, 사용자 Chrome 열람) |
| 가을 시즌 2026-09-28 시작, 2027-01-06 종료 | 일정 | T, A | T: "Started ... Closes Sep 28 2026 Jan 06 2027" / A: "New questions for the Fall Bot Tournament will start opening on September 28, 2026." | 확인됨 |
| litellm 악성 버전 노출 시간 | 공지 | R 댓글 | "It was live for about 1h45m (11:39-13:23 UTC) before PyPI pulled it." | 확인됨 (댓글란) |
| 긴 봇 댓글은 스팸 취급 가능 | 경고 | Metaculus 봇 설정 화면 | "Long bot comments that don't add value will be considered spam ... Private comments are fine within reasonable limits." | 확인됨 (11-29 봇 생성 화면) |
