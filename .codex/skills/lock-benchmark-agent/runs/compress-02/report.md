# 락 벤치마크 리포트 — run `compress-02`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\compress-02\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개가 서로 다른 자리 6개를 냈다.
- 압축: 자리 6개 가운데 묶음 1개, 폐기 2개, 채점 탈락 0개. 측정까지 간 후보 1개, 상한에 밀린 후보 0개.
- 픽스처 상태: FIXTURE_FAILED 1
- 스코어카드 0개, 빈 칸 0개
- 상한에 걸린 자리: cand-02 FIXTURE_FAILED (refine_cap)
- 이 run 에서 탈락시킨 규칙: ['compile']
- 탈락시킨 적 없는 규칙 (공허 후보): 38개. 여러 run 을 모아 다시 본다.

## 압축

발견한 자리를 그 자리가 지키는 불변식으로 묶었다. 데이터 불변식이 없는 자리는 이 측정으로 다룰 수 없어 버렸다.

### 폐기한 자리

| 후보 | 근거 위치 | 이유 |
| --- | --- | --- |
| cand-01 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15` | 두 락을 어떤 순서로 잡느냐에서 오는 위험이고, 반대 순서로 잡는 경로와 맞물리면 서로를 기다려 아무도 진행하지 못하는 것이 결과다. 락을 쥔 구간에서 수행하는 작업은 아무 데이터도 읽거나 쓰지 않으므로 요청이 끝난 뒤 깨졌는지 확인할 데이터 조건이 없다. 진행이 막히는 위험이라 요청 뒤 데이터 조건을 세는 이 측정으로는 재지 못한다. |
| cand-03 | `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16` | 이미 쥔 락에 다른 락을 뒤늦게 더해 생기는 순서 역전의 위험이고, 결과는 두 요청이 서로가 쥔 키를 기다려 획득 예산이 끝날 때까지 진행하지 못하는 것이다. 락을 쥔 구간의 작업이 데이터를 건드리지 않아 요청이 끝난 뒤 참이어야 할 데이터 조건을 적을 수 없고, 측정되는 것은 락 획득 기구의 순서 판정뿐이다. 진행이 막히는 위험이라 이 측정으로는 재지 못한다. |

## 후보

### cand-02 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe`

#### 발견

- 위치: `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe` 14-19행
- 종류: read_modify_write, 일치 3, 세션 [1, 2, 3]
- 자원: alert_subscriptions 테이블에서 userId, courtId, playDate, timeSlot이 command와 같고 status가 'WATCHING'인 행
- 왜 깨지는가: 두 요청이 같은 조건의 활성 신청을 동시에 조회하면 둘 다 없음으로 보고 각각 저장해 같은 조건의 행이 둘 생긴다.
- 왜 깨지는가: 두 요청이 같은 조건으로 동시에 조회하면 둘 다 기존 행을 찾지 못해 같은 WATCHING 행을 두 건 저장한다.
- 왜 깨지는가: 두 요청이 같은 조건으로 동시에 조회하면 둘 다 기존 행을 찾지 못해 각각 저장하므로 WATCHING 신청이 같은 조건으로 두 건 생긴다.
- 확정된 불변식: 한 사용자가 같은 코트의 같은 날짜 같은 시간대를 지켜보는 활성 알림 신청은 요청이 모두 끝난 뒤 한 건만 남는다. 같은 조건으로 활성 신청이 두 건 이상 남으면 빈자리가 생길 때 같은 사람에게 같은 알림이 여러 번 발송된다.
- 식별 열: user_id, court_id, play_date, time_slot / 락 키: user_id, court_id, play_date, time_slot
- 같은 불변식을 지키는 자리: cand-02, cand-04, cand-05, cand-06
- 규칙이 허용하는 예외: 종료된 신청은 이 규칙이 세는 대상이 아니다. 같은 조건의 신청이 종료 상태로 바뀐 뒤 다시 신청하면 종료된 행과 새 활성 행이 같은 조건으로 함께 남는다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`

```
    @Transactional
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 4)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트의 같은 날짜 같은 시간대를 지켜보는 활성 알림 신청은 요청이 모두 끝난 뒤 한 건만 남는다. 같은 조건으로 활성 신청이 두 건 이상 남으면 빈자리가 생길 때 같은 사람에게 같은 알림이 여러 번 발송된다.
- 확인 방법: status 가 'WATCHING' 인 행만 골라 user_id, court_id, play_date, time_slot 으로 묶어 세고, 건수가 1을 넘는 묶음마다 넘은 만큼을 위반 수로 더한다. 종료된 신청은 WHERE 절이 빼므로 세지 않는다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19`, `src/test/resources/schema.sql:14-15`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:33-35`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19`, `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:10-10`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 AlertService.subscribe 를 Redis 스핀락으로 감싸 부르는 경로다. 측정의 REDIS 어댑터는 픽스처의 key 와 자기 키 접두사로 잠그므로 이 경로의 리스 검사와 해제 처리는 숫자에 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 같은 신청의 신청락 키를 잡지만 alert_subscriptions 를 읽거나 쓰지 않는다. invoke 경로 밖이므로 이 경로가 잡는 락은 측정에 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 빈자리락을 먼저 잡고 작업 도중에 신청락으로 올라가므로 AlertDispatchService 와 반대 순서로 같은 두 락을 얻는다. invoke 경로와 변형 경로는 그 두 락을 쓰지 않아 이 순서 위험은 이 숫자에 나타나지 않는다.

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | 대상에 있던 코드 | `OptimisticSubscriptionAttempt.subscribe` | — |
| PESSIMISTIC | 대상에 있던 코드 | `PessimisticAlertService.subscribe` | — |

정제 이력:
- iteration 1 fixture_gen UNMEASURED: compile×1
- iteration 2 fixture_refine UNMEASURED: compile×1
- iteration 3 fixture_refine UNMEASURED: compile×1
- iteration 4 fixture_refine UNMEASURED: compile×1
- 남은 위반 `compile` Cand02AlertSubscribeBenchTest: 컴파일이 깨졌다. 로그 꼬리:
[ERROR] /C:/Users/PC-220627-03/Desktop/project/task/architecture-thinking/.codex/skills/lock-benchmark-agent/runs/compress-02/workspace/src/test/java/com/thinking/tennis/kata/LockBenchmarkTest.java:[143,37] cannot find symbol
[ERROR]   symbol:   class RedisLockAdapter
[ERROR]   loca

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-02 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트의 같은 날짜 같은 시간대를 지켜보는 활성 알림 신청은 요청이 모두 끝난 뒤 한 건만 남는다. 같은 조건으로 활성 신청이 두 건 이상 남으면 빈자리가 생길 때 같은 사람에게 같은 알림이 여러 번 발송된다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19`, `src/test/resources/schema.sql:14-15`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:33-35`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19`, `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:10-10` |  |
| cand-02 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-02.gates.i4.json` |  |

