# LLM 크레딧 신청서 초안 (봄 시즌 2027용)

- 2026-11-29 기준 가을 시즌 신청은 마감. 봄 시즌 시작 몇 주 전에 다시 열린다(주최 측 공지).
- 제출처: 참가 양식 https://forms.gle/aQdYMq9Pisrf1v7d8 의 크레딧 부분. 양식 문항이 바뀌었을 수 있으니 문항에 맞춰 아래 문단을 옮긴다.
- 원칙: 사실만. 꺾쇠 `< >` 는 본인이 확인하고 채운다. 아직 없는 성적·사용자 수 같은 것은 쓰지 않는다.
- 아래 숫자 중 "estimate" 로 표시한 것은 계산 가정이다(근거는 OPS.md 비용 절). 실제 운영 기록이 생기면 `data/forecasts.csv` 의 `cost_usd` 합계로 바꾼다.

---

**Bot name:** <첫 봇 이름>

**Commercial status:** Individual hobbyist. Built and run with personal time and money only, not on behalf of any company. <본인 확인: 회사 장비·계정 미사용, 소속 회사가 예측 봇을 운영하지 않음>

**Open source:** Yes. Code is public at <포크 주소>.

**What the bot does:**
The bot starts from the Metaculus template (forecasting-tools). Research comes from AskNews (latest-news search, one call per question) and a search-grounded LLM. Three forecast samples are drawn per question and combined by median.

The new part is a deterministic review gate that checks every rationale before it is used:
1. Every quoted evidence sentence must appear word-for-word in the research the bot actually retrieved (no fabricated quotes).
2. Every date and numeric threshold in the resolution criteria must be addressed explicitly.
3. A base rate with a number must be stated.
4. The probability or distribution must satisfy range and sum rules.
5. No template placeholders may remain.

A sample that fails gets one automatic retry with the gate's feedback. Samples that still fail are dropped. If every sample fails, the median is pulled toward an uninformative forecast. The gate log is included in each comment.

**Experiment:** My primary bot runs with the gate. My secondary bot runs the same research, models and prompts but leaves the gate in shadow mode (it records what the gate would have flagged and never acts). I log both bots question by question and compare their scores on the same questions. The goal is to measure whether deterministic evidence checks improve forecast accuracy, and on which question types.

**Models requested:** <신청 시점 지원 모델 중 선택, 예: OpenAI 또는 Anthropic 최신 모델 1종> for forecasting and research. The parser runs on a small model, and regex parsing comes first, so few parser calls are needed.

**Estimated usage (estimate):** about 890 questions per season (Spring tournament plus MiniBench). For both bots together that is roughly 39M input tokens and 7.6M output tokens per season. The primary bot alone needs about 60% of that. The free AskNews quota covers search at one call per question.

**Requested amount:** <OPS.md 비용 표에서 고른 모델의 시즌 추정액> (both bots), or <주 봇만 추정액> for the primary bot only.

**Current status (at the time of writing):** <신청 시점 실제 상태만. 예: "running on MiniBench since <날짜> with a free-tier model" / 아직 안 돌았으면 이 줄 삭제>
