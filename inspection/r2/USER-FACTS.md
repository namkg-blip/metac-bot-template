# 사용자 관련 사실 (봇 점검에 필요한 것만)

- 개인 취미 참가. 봇은 개인 PC와 개인 GitHub 계정, GitHub Actions 로 만들고 돌린다. 회사 자원 미사용(사용자 원칙, 2026-11-29).
- Metaculus 사람 계정은 사용자가 직접 가입(2026-11-29).
- 봇 2개는 Claude 가 사용자 지시로 만들었다: 첫 봇 `WaypointRefiner-gatebot`(주 봇), 둘째 `WaypointRefiner-gatebot-v2`(보조 봇).
- GitHub Secrets 이름(사용자가 직접 입력): `METACULUS_TOKEN`, `METACULUS_TOKEN2`, `GEMINI_TOKEN`. 어느 봇 키가 어느 이름에 들어갔는지는 사용자 입력이라 코드에서 계정명으로 확인한다(main.py verify_identities).
- 참가 양식 첫 부분 제출 완료(2026-11-29). 크레딧은 "No".
- LLM: Google AI Studio 무료 키, 결제 미연결. AskNews 는 2026-11-29 가입·무료 사용 신청 메일 발송(승인 대기), 같은 날 API 키를 Secret 에 입력해 환영 크레딧으로 사용 중(2회전 평가자 지적으로 갱신).
