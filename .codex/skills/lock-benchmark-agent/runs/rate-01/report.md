# 락 벤치마크 리포트 — run `rate-01`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\rate-01\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개가 서로 다른 자리 6개를 냈다.
- 압축: 자리 6개 가운데 묶음 1개, 폐기 2개, 채점 탈락 0개. 측정까지 간 후보 1개, 상한에 밀린 후보 0개.
- 픽스처 상태: UNMEASURED 1
- 스코어카드 0개, 빈 칸 0개
- 상한에 걸린 자리: ? COMPRESSION_FAILED (gate)
- 중단: SystemExit — 압축이 게이트를 지나지 못했다. 원장을 보라.
- 이 run 에서 탈락시킨 규칙: ['key_misses_columns', 'unmeasured']
- 탈락시킨 적 없는 규칙 (공허 후보): 38개. 여러 run 을 모아 다시 본다.

## 압축

발견한 자리를 그 자리가 지키는 불변식으로 묶었다. 데이터 불변식이 없는 자리는 이 측정으로 다룰 수 없어 버렸다.

### 폐기한 자리

| 후보 | 근거 위치 | 이유 |
| --- | --- | --- |
| cand-01 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15` | 두 락을 정해진 순서로 함께 쥐는 구간이고, 락을 쥔 뒤 수행하는 작업은 빈 구현의 단계 호출이어서 어떤 데이터도 읽거나 바꾸지 않는다. 동시 요청이 겹칠 때 나타나는 결과는 서로가 쥔 키를 기다려 양쪽이 진행하지 못하는 것이므로, 요청이 모두 끝난 뒤 참이어야 할 데이터 조건으로 적을 수 없다. 위험이 없다는 뜻이 아니라, 불변식 위반을 세는 이 측정으로는 그 위험을 재지 못한다는 뜻이다. |
| cand-03 | `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16` | 먼저 쥔 락을 들고 다른 락을 작업 도중에 추가로 요구하는 획득 순서 문제이고, 락 구간의 작업 역시 빈 구현의 단계 호출이어서 저장되는 데이터가 없다. 반대 순서로 잡는 경로와 맞물릴 때 생기는 결과는 양쪽의 대기이지 데이터가 어긋나는 것이 아니므로, 요청이 끝난 뒤 확인할 데이터 조건이 성립하지 않는다. 불변식 위반을 세는 이 측정으로는 다룰 수 없어 버린다. |

## 후보

### cand-02 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe`

#### 발견

- 위치: `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe` 14-19행
- 종류: read_modify_write, 일치 3, 세션 [1, 2, 3]
- 자원: alert_subscriptions 테이블에서 userId·courtId·playDate·timeSlot이 모두 같고 status='WATCHING'인 행
- 왜 깨지는가: 두 요청이 같은 조건의 활성 신청을 동시에 조회하면 둘 다 없음을 보고 각각 저장하므로 같은 조건의 WATCHING 행이 두 개 생긴다.
- 왜 깨지는가: 같은 키 조합의 두 요청이 동시에 findActive에서 모두 빈 결과를 받으면 둘 다 persist를 수행해 같은 조건의 WATCHING 신청이 두 건 남는다.
- 왜 깨지는가: 두 요청이 같은 조합을 동시에 조회하면 둘 다 빈 결과를 받아 각각 저장하므로 WATCHING 신청 행이 중복으로 삽입된다.
- 확정된 불변식: 한 사용자가 같은 코트의 같은 날짜 같은 시간대에 대해 유효한 알림 신청을 둘 이상 가지지 않는다. 같은 조건으로 다시 신청하면 이미 가진 신청 하나를 그대로 받는다.
- 식별 열: alert_subscriptions.user_id, alert_subscriptions.court_id, alert_subscriptions.play_date, alert_subscriptions.time_slot / 락 키: user_id, court_id, play_date, time_slot
- 같은 불변식을 지키는 자리: cand-02, cand-04, cand-05, cand-06
- 규칙이 허용하는 예외: 이미 끝난 신청은 이 규칙이 세는 대상이 아니다. 끝난 신청이 남아 있으면 같은 조건으로 새 신청을 하나 더 만들 수 있고, 그때도 유효한 신청은 하나다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`

```
return repository.findActive(command)
```

#### 픽스처

- 상태: **UNMEASURED** (iteration 1)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트의 같은 날짜 같은 시간대에 대해 유효한 알림 신청을 둘 이상 가지지 않는다. 같은 조건으로 다시 신청하면 이미 가진 신청 하나를 그대로 받는다.
- 확인 방법: check() 가 alert_subscriptions 에서 status = 'WATCHING' 인 행만 골라 user_id, court_id, play_date, time_slot 으로 묶고 COUNT(*) > 1 인 묶음마다 COUNT(*) - 1 을 위반 건수로 더한다. 묶음이 하나로 남으면 subscribe 가 돌려준 신청이 그 한 행이다. status 가 WATCHING 이 아닌 행은 세지 않으므로 끝난 신청은 집계에서 빠진다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: alert_subscriptions.user_id. keyIndex + 1 을 user_id 로 쓰고 court_id 와 play_date 와 time_slot 은 고정한다. user_id 는 불변식의 식별 열이므로 keyIndex 가 다르면 자원도 다르다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:18-18`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 AlertService.subscribe 를 Redis 락으로 감싸는 경로다. 이 측정의 REDIS 전략은 하네스 어댑터가 픽스처 키로 잠그므로 이 클래스를 거치지 않고, 이 경로가 쓰는 키 이름공간도 어댑터의 것과 달라 측정 중 서로를 막지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:7-9`: 대상의 락 키 생성이다. court_id 와 play_date 와 time_slot 으로만 키를 만들어 user_id 가 빠지므로 불변식의 식별 열과 범위가 다르다. 픽스처는 이 코드를 쓰지 않고 네 열로 키를 만든다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 신청 락과 빈자리 락을 함께 얻는 발송 경로다. alert_subscriptions 행을 읽거나 쓰지 않고 invoke 경로가 이 락들을 얻지도 않으므로 측정에 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 발송 경로와 같은 두 락을 반대 순서로 얻는 갱신 경로다. invoke 경로와 변형 경로가 이 두 락을 얻지 않으므로 그 순서 차이의 위험은 이 측정의 숫자에 나타나지 않는다.

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | 대상에 있던 코드 | `OptimisticSubscriptionAttempt.subscribe` | — |
| PESSIMISTIC | 대상에 있던 코드 | `PessimisticAlertService.subscribe` | — |

정제 이력:
- iteration 1 fixture_gen UNMEASURED: unmeasured×1
- 남은 위반 `unmeasured` AlertSubscribeRateBenchTest: 이 회차에 쓰지 않은 파일이 컴파일되지 않았다. 모델이 고칠 수 없는 원인이다: LockBenchmarkTest.java. 로그 꼬리:
[ERROR] /C:/Users/PC-220627-03/Desktop/project/task/architecture-thinking/.codex/skills/lock-benchmark-agent/runs/rate-01/workspace/src/test/java/com/thinking/tennis/kata/LockBenchmarkTest.java:[156,89] cannot find symbol
  

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-02 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트의 같은 날짜 같은 시간대에 대해 유효한 알림 신청을 둘 이상 가지지 않는다. 같은 조건으로 다시 신청하면 이미 가진 신청 하나를 그대로 받는다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:18-18` |  |
| cand-02 | 양쪽 빨간불 | 측정 | UNMEASURED | `cand-02.gates.i1.json` |  |

