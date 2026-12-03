# 락 벤치마크 리포트 — run `alert-kata-05`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\alert-kata-05\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개. 후보 2개가 들어가고 14개가 상한에 잘렸다.
- 픽스처 상태: FIXTURE_FAILED 2
- 스코어카드 0개, 빈 칸 0개
- 상한에 걸린 자리: cand-01 FIXTURE_FAILED (refine_cap), cand-02 FIXTURE_FAILED (refine_cap)
- 이 run 에서 탈락시킨 규칙: ['compile', 'write_scope']
- 탈락시킨 적 없는 규칙 (공허 후보): 26개. 여러 run 을 모아 다시 본다.

## 후보

### cand-01 — `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch` 15-21행
- 종류: existing_lock, 일치 2, 세션 [1, 2]
- 자원: Redis 키 lock:alert:court{courtId}:{playDate}:{timeSlot}와 lock:availability:court{courtId}:{playDate} 두 키를 함께 보유한 구간
- 왜 깨지는가: 이 경로가 신청락을 먼저 집는 동안 다른 경로가 빈자리락을 먼저 집으면 두 요청이 서로의 나머지 키를 기다린다.
- 왜 깨지는가: 같은 코트·날짜의 두 경로가 동시에 들어와 알림 키와 빈자리 키를 서로 반대 순서로 잡으면 각자 상대가 쥔 키를 기다려 예산이 끝날 때까지 아무도 진행하지 못한다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-16`

```
LockRequest alert = LockRequest.alert(subscription);
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 같은 사용자가 같은 코트와 같은 날짜와 같은 시간대에 가진 WATCHING 신청은 최대 하나다.
- 확인 방법: 회차 끝에 alert_subscriptions 의 WATCHING 행을 user_id, court_id, play_date, time_slot 으로 묶어 둘 이상인 묶음을 세고 그 수를 위반 건수로 돌려준다. 남은 행 수도 detail 에 적는다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id
- 근거: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:20-20`, `src/main/java/com/thinking/tennis/kata/LockPathSteps.java:11-11`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:106-106`, `src/test/resources/schema.sql:14-14`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OrderedLockFacade.java:76-89`: 창구의 Redis 획득은 비교 대상 전략이 들어갈 자리다. 픽스처는 즉시 허가하는 명령 집합을 넣어 배타성을 전략 어댑터에 맡기므로 이 획득의 배타성 자체는 측정 대상이 아니다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 같은 두 키를 쥐지만 빈자리락을 먼저 잡고 신청락을 작업 도중에 올리는 반대 경로다. invoke 가 부르지 않으므로 두 경로가 엮이는 자리는 이 격자에서 관찰되지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 재시도 루프와 충돌 셈을 하네스가 대신하므로 변형은 한 번의 시도만 부른다. 대상의 이 루프는 호출되지 않고 상한 5만 가져온다.

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | **하네스가 더한 구현** | `DispatchSpan.withVersionCheck` | invoke 와 같은 AlertDispatchService.dispatch 구간을 지나 같은 findActive 와 같은 save 를 부르고, 그 앞에서 kata_users 의 version 을 조건부로 올리는 것만 다르다. |
| PESSIMISTIC | **하네스가 더한 구현** | `DispatchSpan.withRowLock` | invoke 와 같은 AlertDispatchService.dispatch 구간을 지나 같은 findActive 와 같은 save 를 부르고, 그 앞에서 kata_users 행을 FOR UPDATE 로 잡는 것만 다르다. |

하네스가 더한 구현의 숫자는 대상의 코드에서 나온 것이 아니다. 얹힌 내용은 `cand-01.laid.i3.diff` 에 있고 사람이 대조할 자리다.

정제 이력:
- iteration 1 fixture_gen UNMEASURED: compile×1
- iteration 2 fixture_refine FAIL: write_scope×60
- iteration 3 fixture_refine FAIL: write_scope×60
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertDispatchService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertLockKey.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertRepository.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertSubscription.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AvailabilityLockKey.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AvailabilityRefreshService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/DistributedAlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/EscalateResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/KataApplication.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/KataUser.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockKind.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockOrder.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathOutcome$Status.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathOutcome.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathSteps$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathSteps.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPaths.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockRequest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockSession.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockStep.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockToken.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedOutcome$Status.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedOutcome.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedSectionHook$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedSectionHook.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedWork.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OptimisticAlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OptimisticConflictException.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OrderedLockFacade$Acquisition.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OrderedLockFacade.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/PessimisticAlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RedisSpinLock.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/ReleaseMode.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/ReleaseResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryAttemptHook$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryAttemptHook.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$2.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$3.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$4.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$5.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$6.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryMetrics.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryPolicy.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/SubscribeCommand.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/SubscribeOutcome$Status.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/SubscribeOutcome.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/compile/default-compile/createdFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/compile/default-compile/inputFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/testCompile/default-testCompile/createdFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/testCompile/default-testCompile/inputFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/application.properties: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/AlertDispatchBenchmarkFixture$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/AlertDispatchBenchmarkFixture.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/DispatchSpan$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/DispatchSpan.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/schema.sql: 쓰기 범위 ('src/test/',) 밖에 얹혔다

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

### cand-02 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe` 14-19행
- 종류: read_modify_write, 일치 2, 세션 [1, 2]
- 자원: alert_subscriptions 테이블에서 userId·courtId·playDate·timeSlot이 같고 status가 'WATCHING'인 행
- 왜 깨지는가: 두 요청이 같은 조건으로 조회해 둘 다 없음을 보고 각각 저장하면 같은 신청 행이 중복으로 쌓인다.
- 왜 깨지는가: 같은 신청 조건으로 두 요청이 동시에 들어오면 둘 다 findActive에서 빈 결과를 보고 각각 persist해 동일 조건의 WATCHING 행이 중복 삽입된다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`

```
return repository.findActive(command)
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 같은 사용자가 같은 코트·날짜·시간대로 신청하면 감시 중인 신청 행은 많아도 하나다.
- 확인 방법: status='WATCHING' 인 행을 user_id, court_id, play_date, time_slot 으로 묶어 COUNT(*) > 1 인 묶음을 뽑고, 각 묶음의 초과 행 수를 더해 위반 건수로 돌려준다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/test/resources/schema.sql:15-15`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 같은 신청 행에 닿지만 invoke 가 부르지 않는다. 이 줄들은 OptimisticSubscriptionAttempt.subscribe 를 충돌 예외마다 다시 부르는 재시도 루프이고, 픽스처는 이 루프 대신 하네스의 재시도로 같은 시도 메서드를 부른다. 그래서 신청 행을 읽고 쓰는 일은 이 줄들이 아니라 그 시도 메서드에서 일어난다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-14`: invoke 가 부르지 않는 별도 입구의 트랜잭션 경계다. 같은 조회와 저장을 사용자 행 잠금 뒤에서 하므로 같은 신청 행에 닿지만, 픽스처는 이 입구를 invoke 가 아니라 PESSIMISTIC 변형으로만 들어간다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34`: invoke 가 부르지 않는다. PESSIMISTIC 변형이 부르는 PessimisticAlertService.subscribe 만 거쳐 닿고, 이 줄이 잠그는 것은 신청 행이 아니라 kata_users 의 사용자 행이어서 불변식의 식별 열 가운데 user_id 하나만 가른다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:38-38`: invoke 가 부르지 않는다. OPTIMISTIC 변형이 부르는 OptimisticSubscriptionAttempt.subscribe 만 거쳐 닿고, 이 줄이 읽는 것은 신청 행이 아니라 kata_users 의 version 열이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 조회와 저장을 Redis 락으로 감싸 같은 신청 행을 쓰지만 invoke 가 부르지 않는 별도 입구다. 그 락 키는 AlertLockKey 로 만들어 user_id 를 담지 않아 불변식의 식별 열보다 좁다.

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | 대상에 있던 코드 | `OptimisticSubscriptionAttempt.subscribe` | — |
| PESSIMISTIC | 대상에 있던 코드 | `PessimisticAlertService.subscribe` | — |

정제 이력:
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine FAIL: write_scope×101
- iteration 3 fixture_refine FAIL: write_scope×101
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertDispatchService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertLockKey.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertRepository.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AlertSubscription.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AvailabilityLockKey.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/AvailabilityRefreshService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/DistributedAlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/EscalateResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/KataApplication.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/KataUser.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockKind.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockOrder.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathOutcome$Status.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathOutcome.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathSteps$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPathSteps.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockPaths.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockRequest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockSession.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockStep.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockToken.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedOutcome$Status.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedOutcome.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedSectionHook$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedSectionHook.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/LockedWork.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OptimisticAlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OptimisticConflictException.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OrderedLockFacade$Acquisition.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/OrderedLockFacade.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/PessimisticAlertService.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RedisSpinLock.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/ReleaseMode.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/ReleaseResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryAttemptHook$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryAttemptHook.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$2.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$3.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$4.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$5.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff$6.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryBackoff.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryMetrics.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/RetryPolicy.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/SubscribeCommand.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/SubscribeOutcome$Status.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/classes/com/thinking/tennis/kata/SubscribeOutcome.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/compile/default-compile/createdFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/compile/default-compile/inputFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/testCompile/default-testCompile/createdFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/maven-status/maven-compiler-plugin/testCompile/default-testCompile/inputFiles.lst: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/surefire-reports/TEST-com.thinking.tennis.kata.SubscriptionDuplicateBenchTest.xml: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/surefire-reports/com.thinking.tennis.kata.SubscriptionDuplicateBenchTest.txt: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/application.properties: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/AlertSubscriptionTest$RequestResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/AlertSubscriptionTest$Scenario.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/AlertSubscriptionTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/AlertWorkDurationTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/CrossResourceDeadlockTest$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/CrossResourceDeadlockTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/FairQueueResourceComparisonTest$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/FairQueueResourceComparisonTest$ParticipantResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/FairQueueResourceComparisonTest$RoundResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/FairQueueResourceComparisonTest$RoundState.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/FairQueueResourceComparisonTest$Strategy.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/FairQueueResourceComparisonTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/LockComparisonTest$LockStrategy.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/LockComparisonTest$RequestResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/LockComparisonTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/QueueWaitComparisonTest$BenchmarkRound.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/QueueWaitComparisonTest$ConditionPubSub.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/QueueWaitComparisonTest$ParticipantResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/QueueWaitComparisonTest$WaitStrategy.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/QueueWaitComparisonTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RedisPubSubQueueWaitComparisonTest$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RedisPubSubQueueWaitComparisonTest$ParticipantResult.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RedisPubSubQueueWaitComparisonTest$RedisRound.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RedisPubSubQueueWaitComparisonTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RedisSpinLockTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryJitterComparisonTest$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryJitterComparisonTest$RequestTiming.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryJitterComparisonTest$RoundShape.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryJitterComparisonTest$Scale.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryJitterComparisonTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryWaitCurveTest$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryWaitCurveTest$Setting.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/RetryWaitCurveTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/SubscriptionDuplicateBenchTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/SubscriptionDuplicateFixture.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/TtlFirstCallTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/TtlOverrunTest$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/TtlOverrunTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/TtlUnderrunTest$1.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/TtlUnderrunTest$Observation.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/TtlUnderrunTest$SectionTracker.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/TtlUnderrunTest.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/com/thinking/tennis/kata/ZombieLockHolder.class: 쓰기 범위 ('src/test/',) 밖에 얹혔다
- 남은 위반 `write_scope` target/test-classes/schema.sql: 쓰기 범위 ('src/test/',) 밖에 얹혔다

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-01 | 후보 좌표 | 측정 | 일치 2/3 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21` |  |
| cand-01 | 불변식이 업무 규칙인가 | 추정 | 같은 사용자가 같은 코트와 같은 날짜와 같은 시간대에 가진 WATCHING 신청은 최대 하나다. | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:20-20`, `src/main/java/com/thinking/tennis/kata/LockPathSteps.java:11-11`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:106-106`, `src/test/resources/schema.sql:14-14` |  |
| cand-01 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-01.gates.i3.json` |  |
| cand-01 | OPTIMISTIC 변형이 invoke 와 같은 업무인가 | 추정 | invoke 와 같은 AlertDispatchService.dispatch 구간을 지나 같은 findActive 와 같은 save 를 부르고, 그 앞에서 kata_users 의 version 을 조건부로 올리는 것만 다르다. | `cand-01.laid.i3.diff` |  |
| cand-01 | PESSIMISTIC 변형이 invoke 와 같은 업무인가 | 추정 | invoke 와 같은 AlertDispatchService.dispatch 구간을 지나 같은 findActive 와 같은 save 를 부르고, 그 앞에서 kata_users 행을 FOR UPDATE 로 잡는 것만 다르다. | `cand-01.laid.i3.diff` |  |
| cand-02 | 후보 좌표 | 측정 | 일치 2/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 같은 사용자가 같은 코트·날짜·시간대로 신청하면 감시 중인 신청 행은 많아도 하나다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/test/resources/schema.sql:15-15` |  |
| cand-02 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-02.gates.i3.json` |  |

