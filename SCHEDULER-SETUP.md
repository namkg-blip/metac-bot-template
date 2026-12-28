# 외부 예약 설정 (cron-job.org)

GitHub 예약 실행이 2026-12-24부터 크게 줄어(하루 8~9회, 최장 7.3시간 공백) 외부 예약 서비스가 수동 실행과 같은 방식으로 봇을 돌리게 한다. GitHub 예약은 예비로 그대로 둔다.

## 1. GitHub 토큰 (사용자가 직접 발급)

1. 아래 주소를 열면 이름, 180일 만료, Actions 쓰기 권한이 채워져 있다.
   `https://github.com/settings/personal-access-tokens/new?name=metac-bot-scheduler&expires_in=180&actions=write`
2. Repository access 에서 **Only select repositories** 를 고르고 `metac-bot-template` 하나만 선택한다.
3. Permissions 에 Actions: Read and write 가 있는지 확인한다. Metadata: Read 는 자동으로 붙는다. 다른 권한은 넣지 않는다.
4. Generate token 을 누르고 토큰을 복사한다. 이 화면에서 한 번만 보인다.

토큰은 cron-job.org 의 Authorization 칸에만 붙여넣는다. 채팅, 파일, 저장소에 적지 않는다.

이 토큰이 새어 나가면 이 저장소의 워크플로를 실행하거나 끄고 실행 기록을 지울 수 있다. 코드를 고치거나 저장된 API 키를 읽는 권한은 없다. 의심되면 GitHub 토큰 목록에서 바로 삭제한다.

cron-job.org 개인정보 안내에는 작업의 로그인 정보를 암호화하지 않고 보관한다고 적혀 있고, 헤더를 어떻게 보관하는지는 나와 있지 않다. 토큰이 평문으로 보관된다고 보고 권한을 위처럼 최소로 둔다. 작업 기록에 응답을 저장하는 설정은 켜지 않는다.

## 2. cron-job.org 작업

가입은 `https://console.cron-job.org/signup` 에서 사용자가 한다. 작업은 하나만 만든다.

| 항목 | 값 |
|---|---|
| Title | metac forecast |
| URL | `https://api.github.com/repos/namkg-blip/metac-bot-template/actions/workflows/run_bots.yaml/dispatches` |
| Schedule | 10분마다 |
| Request method | POST |
| Header `Authorization` | `Bearer ` 뒤에 한 칸 띄고 토큰 |
| Header `Accept` | `application/vnd.github+json` |
| Header `X-GitHub-Api-Version` | `2026-03-10` |
| Header `Content-Type` | `application/json` |
| Request body | `{"ref":"main"}` |
| 알림 | 실패 시, 자동 비활성화 시 이메일 |

연속 25회 넘게 실패하면 서비스가 작업을 끈다. 그래서 비활성화 알림을 켠다.

## 3. 확인

- 시험 실행 결과가 200번대면 정상이다. 401은 토큰이 틀렸거나 만료된 것, 403이나 404는 권한이나 저장소 선택이 빠진 것이다.
- `python scripts/check_schedule.py` 에 workflow_dispatch 실행이 10분 간격으로 늘어나는지 본다.
- 새 문항이 없는 실행은 모델을 부르지 않으므로 비용이 들지 않는다.

## 4. 멈추기

cron-job.org 에서 작업을 끈다. 봇 전체를 멈추려면 저장소 변수 `BOTS_ENABLED` 를 `false` 로 바꾼다.
