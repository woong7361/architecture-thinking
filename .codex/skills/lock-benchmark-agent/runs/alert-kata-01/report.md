# 락 벤치마크 리포트 — run `alert-kata-01`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\alert-kata-01\workspace`
- 발견 세션 3개. 후보 5개가 들어가고 3개가 상한에 잘렸다.
- 픽스처 상태: FIXTURE_FAILED 5
- 스코어카드 0개, 빈 칸 0개
- 상한에 걸린 자리: cand-01 FIXTURE_FAILED (refine_cap), cand-02 FIXTURE_FAILED (refine_cap), cand-03 FIXTURE_FAILED (refine_cap), cand-04 FIXTURE_FAILED (refine_cap), cand-05 FIXTURE_FAILED (refine_cap)
- 이 run 에서 탈락시킨 규칙: ['compile', 'quote_mismatch', 'role_breach', 'schema_violation']
- 탈락시킨 적 없는 규칙 (공허 후보): 15개. 여러 run 을 모아 다시 본다.

## 후보

### cand-01 — `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch` 15-21행
- 종류: existing_lock, 일치 3, 세션 [1, 2, 3]
- 자원: Redis 락 키 lock:alert:court{courtId}:{playDate}:{timeSlot} 와 lock:availability:court{courtId}:{playDate} 두 개를 한 번에 선언해 보유한다
- 왜 깨지는가: 넘긴 목록의 순서가 그대로 쓰이면 같은 코트·날짜를 갱신 경로와 동시에 처리할 때 두 키를 반대로 집어 서로를 기다린다.
- 왜 깨지는가: 같은 두 키를 반대 순서로 잡는 경로와 동시에 돌면 서로 상대가 쥔 두 번째 락을 기다려 예산이 끝날 때까지 맞물린다.
- 왜 깨지는가: 같은 코트·날짜의 갱신 경로가 반대 순서로 두 키를 잡으면 서로가 쥔 키를 기다려 양쪽이 획득 예산을 다 쓰고 멈춘다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-18`

```
        LockRequest alert = LockRequest.alert(subscription);
        LockRequest availability =
                LockRequest.availability(subscription.courtId(), subscription.playDate());
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 같은 코트·날짜·시간대의 알림 발송 작업은 한 번에 한 경로만 수행한다. 한 경로가 그 자원의 신청락과 빈자리락을 모두 쥐고 작업에 들어가 있는 동안 다른 경로는 같은 자원의 작업에 들어가지 못한다
- 확인 방법: 픽스처가 창구에 넘기는 LockPathSteps 의 afterBothLocked 가 두 락을 모두 쥐었다고 보고 들어오는 자리다. 들어올 때 그 자원의 진입 수를 하나 올리고 작업 시간만큼 머문 뒤 내린다. 올린 값이 1보다 크면 같은 자원의 작업에 두 경로가 함께 들어와 있었던 것이므로 위반 1건으로 센다. check 는 자원마다 쌓인 그 건수를 모두 더해 돌려준다. 획득에 실패해 작업에 들어가지 못한 호출은 임계 구역을 밟지 않았으므로 세지 않는다. 창구의 임차 기한은 300ms, 작업은 두 락 구간 40ms 와 빈자리락만 쥔 구간 20ms 로 두어 한 경로가 혼자 돌면 기한 안에 끝나고, 두 경로가 서로의 두 번째 락을 기다려 맞물릴 때만 기한이 먼저 지나 양쪽이 같은 구간에 들어오게 했다
- 락 키: court_id + play_date + time_slot. keyIndex 가 바꾸는 열: court_id
- 근거: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:20-20`, `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:21-23`, `src/main/java/com/thinking/tennis/kata/OrderedLockFacade.java:23-25`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: subscribe 가 AlertLockKey.of 로 같은 신청락 키를 쥐지만 창구를 거치지 않고 락 하나만 다루는 별도 입구다. 픽스처의 invoke 가 부르는 경로가 아니므로 이 구간의 진입 수에 들어오지 않는다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/LockPaths.java:11-41`: acquireBoth 는 호출자가 넘긴 두 키를 그 순서로 쥐는 공유 절차이므로 같은 두 락에 반대 순서로 닿을 수 있지만, 지금 main 에 호출자가 없어 측정 경로와 동시에 돌지 않는다

정제 이력:
- iteration 1 fixture_gen FAIL: role_breach×3, schema_violation×3
- iteration 2 fixture_refine UNMEASURED: compile×1
- iteration 3 fixture_refine UNMEASURED: compile×1
- 남은 위반 `compile` DispatchOrderBenchmarkTest: 게이트 JSON 이 나오지 않았다. 로그 꼬리:
[ERROR] /C:/Users/PC-220627-03/Desktop/project/task/architecture-thinking/.codex/skills/lock-benchmark-agent/runs/alert-kata-01/workspace/src/test/java/com/thinking/tennis/kata/DispatchOrderBenchmarkTest.java:[3,26] cannot find symbol
  symbol:   class BenchHarness
  locat

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

### cand-02 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe` 14-19행
- 종류: read_modify_write, 일치 3, 세션 [1, 2, 3]
- 자원: alert_subscriptions 행 중 userId=command.userId() and courtId=command.courtId() and playDate=command.playDate() and timeSlot=command.timeSlot() and status='WATCHING' 인 행
- 왜 깨지는가: 같은 키 조합으로 두 요청이 동시에 들어오면 둘 다 findActive 에서 빈 결과를 보고 각각 persist 해서 중복 신청 행이 두 개 생긴다.
- 왜 깨지는가: 같은 조건의 두 요청이 동시에 조회하면 둘 다 기존 신청이 없다고 보고 각각 저장해 같은 신청 행이 두 건 생긴다.
- 왜 깨지는가: 같은 조건의 신청이 동시에 들어오면 두 요청이 모두 조회에서 빈 결과를 보고 각각 WATCHING 행을 넣어 중복 구독이 생긴다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`

```
        return repository.findActive(command)
                .orElseGet(() -> repository.save(new AlertSubscription(command)))
                .id();
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트의 같은 날짜, 같은 시간대에 대해 가지는 진행 중 알림 신청은 많아야 하나다. 이미 진행 중인 신청이 있으면 새 신청을 만들지 않고 그것을 돌려준다.
- 확인 방법: check()는 status가 WATCHING인 alert_subscriptions 행을 user_id, court_id, play_date, time_slot으로 묶어 건수가 2 이상인 묶음만 골라, 각 묶음의 건수에서 1을 뺀 값을 모두 더해 위반 건수로 돌려준다. 위반이 있으면 첫 묶음의 사용자와 행 수를 detail에 적는다.
- 락 키: 요청의 user_id, court_id, play_date, time_slot 네 값을 수직선으로 이은 문자열. 불변식이 쓰는 식별 열 조합과 같은 넓이다. 대상의 AlertLockKey 는 user_id 를 빼고 만들어 이보다 넓으므로 가져다 쓰지 않는다.. keyIndex 가 바꾸는 열: user_id. court_id와 play_date와 time_slot은 고정이므로 keyIndex가 다르면 식별 열 조합이 달라 서로 다른 행 집합을 건드린다. reset()은 keyIndex 0부터 255까지에 해당하는 kata_users 행 256개를 미리 넣어 외래 키 선행 데이터를 채운다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-20`: 같은 WATCHING 행 집합에 쓰지만 데이터 접근 코드가 바뀐 변형이므로 variant(PESSIMISTIC)로만 불린다. invoke 경로에는 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-24`: 같은 WATCHING 행 집합에 쓰지만 사용자 version 열로 충돌을 가리는 변형이므로 variant(OPTIMISTIC)로만 불린다. invoke 경로에는 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: AlertService.subscribe를 Redis 스핀 락으로 감싸 같은 행 집합에 닿지만, 빈이 아니라 테스트가 직접 조립하는 객체이고 그 락 키는 user_id가 없어 불변식의 식별 열보다 넓다. 분산 락 칸은 벤치마크의 REDIS 어댑터가 덮는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 신청을 입력으로 받지만 두 락을 순서대로 잡는 경로만 돌리고 alert_subscriptions 행을 읽거나 쓰지 않는다.

정제 이력:
- iteration 1 fixture_gen FAIL: schema_violation×9, role_breach×4
- iteration 2 fixture_refine FAIL: schema_violation×1
- iteration 3 fixture_refine UNMEASURED: compile×1
- 남은 위반 `compile` AlertSubscribeBenchTest: 게이트 JSON 이 나오지 않았다. 로그 꼬리:
[ERROR] /C:/Users/PC-220627-03/Desktop/project/task/architecture-thinking/.codex/skills/lock-benchmark-agent/runs/alert-kata-01/workspace/src/test/java/com/thinking/tennis/kata/DispatchOrderBenchmarkTest.java:[128,9] cannot find symbol
  symbol:   variable BenchHarness
  l

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

### cand-03 — `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java` `refresh`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java` `refresh` 16-27행
- 종류: existing_lock, 일치 3, 세션 [1, 2, 3]
- 자원: Redis 락 키 lock:availability:court{courtId}:{playDate} 를 먼저 쥐고, 작업 도중 lock:alert:court{courtId}:{playDate}:{foundTimeSlot} 를 추가로 쥔다
- 왜 깨지는가: 빈자리락을 쥔 상태에서 신청락을 뒤늦게 추가하므로, 신청락을 먼저 쥔 발송 경로가 같은 코트·날짜의 빈자리락을 기다리면 두 경로가 서로를 막는다.
- 왜 깨지는가: 빈자리락을 쥔 뒤에야 신청락을 추가로 잡으므로, 신청락을 먼저 쥔 요청과 동시에 들어오면 두 구간이 서로를 기다린다.
- 왜 깨지는가: 빈자리락을 쥔 채 신청락을 올려 잡는 동안 같은 코트·날짜의 발송 경로가 신청락을 먼저 쥐고 빈자리락을 기다리면 두 경로가 서로를 기다린다.
- 근거 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:18-19`

```
        LockRequest availability = LockRequest.availability(courtId, playDate);
        LockRequest alert = LockRequest.alert(new SubscribeCommand(0L, courtId, playDate, foundTimeSlot));
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 같은 코트와 같은 날짜의 빈자리 현황 갱신은 서로 겹치지 않는다. 갱신 한 건은 앞선 갱신이 모두 반영된 현황을 읽고 그 위에 자기 기록을 남긴다. 그래서 같은 코트와 같은 날짜에서 두 갱신이 같은 현황 판본을 읽은 기록은 남지 않는다.
- 확인 방법: check() 는 bench_availability_refresh 를 court_id, play_date, seen_version 으로 묶어 둘 이상이 들어온 묶음을 조회하고, 행이 n개인 묶음마다 위반 n-1 건으로 세어 합을 InvariantResult 의 위반 수로 낸다. seen_version 은 그 갱신이 빈자리락을 쥔 구간에서 읽은 같은 코트·날짜의 기록 수이므로, 갱신이 겹치지 않으면 0부터 하나씩 늘어나 서로 다르고, 겹치면 같은 값이 둘 이상 적힌다. 임계 구역은 판본을 afterFirstLocked 에서 읽고 afterBothLocked 에서 적으므로 읽기와 쓰기 사이에 신청락 획득 구간이 들어간다.
- 락 키: 빈자리락 lock:availability:court{courtId}:{playDate} 를 먼저 쥐고, 작업 도중 신청락 lock:alert:court{courtId}:{playDate}:{foundTimeSlot} 를 추가로 쥔다. 두 키 모두 courtId 와 playDate 에서 나온다.. keyIndex 가 바꾸는 열: court_id
- 근거: `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:18-23`, `src/main/java/com/thinking/tennis/kata/AvailabilityLockKey.java:10-10`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:8-8`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 같은 코트·날짜의 빈자리락과 신청락을 모두 선언해 창구에 넘기므로 같은 두 락 키에 닿는다. 픽스처의 invoke 는 갱신 경로만 호출하므로 이 구간은 한 번도 실행되지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 코트·날짜·시간대의 신청락 키를 직접 쥔다. 알림 신청 자원을 다루는 별도 진입점이고 픽스처의 invoke 경로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19`: 비관적·낙관적 변형과 함께 alert_subscriptions 를 고치는 구간이고 빈자리 현황 갱신 자원에는 닿지 않는다. 그래서 이 픽스처의 variant 로 제공하지 않는다.

정제 이력:
- iteration 1 fixture_gen FAIL: schema_violation×7
- iteration 2 fixture_refine FAIL: schema_violation×4, role_breach×3
- iteration 3 fixture_refine UNMEASURED: compile×1
- 남은 위반 `compile` AvailabilityRefreshBenchTest: 게이트 JSON 이 나오지 않았다. 로그 꼬리:
[INFO] 8 errors 
[INFO] -------------------------------------------------------------
[INFO] ------------------------------------------------------------------------
[INFO] BUILD FAILURE
[INFO] ------------------------------------------------------------------------
[INFO]

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

### cand-04 — `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java` `subscribe`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java` `subscribe` 22-54행
- 종류: existing_lock, 일치 3, 세션 [1, 2, 3]
- 자원: Redis 키 lock:alert:court{courtId}:{playDate}:{timeSlot} 로 보호되는 alert_subscriptions 의 같은 courtId·playDate·timeSlot 신청 행
- 왜 깨지는가: 리스가 작업보다 먼저 만료되면 두 요청이 같은 키의 락을 동시에 보유한 채 inner.subscribe 의 조회·삽입 구간에 들어가 중복 행을 만든다.
- 왜 깨지는가: 임계 구역의 작업이 리스보다 길어지면 키가 먼저 만료되어 다른 요청이 같은 키의 락을 얻고 같은 신청 행을 동시에 만든다.
- 왜 깨지는가: 같은 코트·날짜·시간대 키의 두 요청이 동시에 들어와 락을 함께 통과하면 안쪽 subscribe 의 조회와 삽입이 겹쳐 중복 구독이 생긴다.
- 근거 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:23-23`

```
String key = AlertLockKey.of(command);
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트의 같은 날짜, 같은 시간대에 대해 보유하는 감시 중 알림 신청은 하나다.
- 확인 방법: status 가 WATCHING 인 alert_subscriptions 행을 user_id, court_id, play_date, time_slot 으로 묶어 건수가 2 이상인 묶음만 남기고, 묶음마다 건수에서 1 을 뺀 값을 모두 더해 위반 수로 낸다. 위반이 있으면 첫 묶음의 사용자와 코트와 시간대와 건수를 detail 에 적는다.
- 락 키: 픽스처의 key 는 user_id|court_id|play_date|time_slot 을 이어 붙인 문자열이고 자원을 가르는 열 전부를 담는다. 코트와 날짜와 시간대는 고정이므로 keyIndex 가 다르면 user_id 가 달라 다른 키가 되고, 같으면 같은 키가 된다. 대상 코드의 키 생성은 user_id 를 빼므로 어댑터는 그 키를 쓰지 않는다.. keyIndex 가 바꾸는 열: user_id
- 근거: `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:23-23`, `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:41-41`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:8-8`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-19`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-20`: 같은 WATCHING 행을 조회하고 삽입하지만 Redis 락을 거치지 않고 사용자 행의 쓰기 락으로만 동기화한다. 픽스처의 invoke 는 DistributedAlertService 만 부르고 이 구간은 variant(PESSIMISTIC) 으로만 닿는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-24`: 같은 WATCHING 행을 조회하고 삽입하지만 사용자 행의 version 비교로만 동기화하고 Redis 락을 거치지 않는다. 픽스처의 invoke 밖이고 variant(OPTIMISTIC) 으로만 닿는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19`: 공개된 서비스 메서드여서 DistributedAlertService 를 거치지 않는 호출자도 같은 행을 쓸 수 있다. invoke 는 이 구간을 Redis 락 안에서만 부르므로 락 없이 직접 부르는 자리는 측정 밖이다.

정제 이력:
- iteration 1 fixture_gen FAIL: schema_violation×8, role_breach×3
- iteration 2 fixture_refine UNMEASURED: compile×1
- iteration 3 fixture_refine UNMEASURED: compile×1
- 남은 위반 `compile` DistributedAlertBenchmarkTest: 게이트 JSON 이 나오지 않았다. 로그 꼬리:
[INFO] Finished at: 2026-12-02T11:44:13+09:00
[INFO] ------------------------------------------------------------------------
[ERROR] Failed to execute goal org.apache.maven.plugins:maven-compiler-plugin:3.14.1:testCompile (default-testCompile) on project alert-kata: Compi

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

### cand-05 — `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java` `subscribe`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java` `subscribe` 15-24행
- 종류: existing_lock, 일치 3, 세션 [1, 2, 3]
- 자원: kata_users 행 중 id=command.userId() 인 행의 version 컬럼, 그리고 같은 트랜잭션에서 삽입하는 alert_subscriptions 의 userId·courtId·playDate·timeSlot·status='WATCHING' 행
- 왜 깨지는가: version 조건부 UPDATE 가 없으면 두 요청이 같은 version 을 읽고 둘 다 통과해 조회·삽입 구간에 함께 들어가 중복 행을 만든다.
- 왜 깨지는가: 두 요청이 같은 version 을 읽으면 조건부 갱신에서 한쪽만 1행을 바꾸고 다른 쪽은 충돌 예외로 떨어져 신청 저장까지 가지 못한다.
- 왜 깨지는가: 버전 선점에서 한쪽이 탈락하지 않으면 같은 사용자의 두 요청이 모두 빈 조회 결과를 보고 같은 조건의 WATCHING 행을 각각 넣는다.
- 근거 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-18`

```
        long version = repository.currentUserVersion(command.userId());
        if (!repository.advanceUserVersion(command.userId(), version)) {
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 한 코트의 한 날짜, 한 시간대에 대해 보유하는 알림 신청은 많아야 하나다. 같은 조건으로 다시 신청하면 새 신청을 만들지 않고 이미 지켜보고 있는 신청을 그대로 쓴다.
- 확인 방법: 회차가 끝난 뒤 alert_subscriptions 에서 status 가 WATCHING 인 행을 user_id, court_id, play_date, time_slot 으로 묶어 행이 둘 이상인 묶음만 남기는 쿼리 하나를 돌린다. 묶음마다 행 수에서 1 을 뺀 값을 더해 위반 건수로 돌려주고, 첫 묶음의 사용자와 조건을 detail 에 담는다.
- 락 키: 불변식의 식별 열 네 개를 이어 만든다. user_id, court_id, play_date, time_slot 을 구분자로 이은 문자열이고 keyIndex 가 user_id 를 바꾼다. 대상의 AlertLockKey 는 user_id 를 담지 않아 이 불변식보다 넓고 version 선점은 user_id 하나만 쥐므로 역시 넓어 둘 다 가져다 쓰지 않는다.. keyIndex 가 바꾸는 열: user_id
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:16-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-18`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-24`: 같은 WATCHING 행 집합에 신청을 넣지만 version 선점을 앞에 둔 별도 입구다. 선점 자체가 낙관적 락이어서 전략 없음 행의 기준이 될 수 없으므로 invoke 가 아니라 낙관적 락 변형으로 호출한다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 같은 행 집합에 닿지만 version 선점 입구를 재시도로 감싸는 바깥 층이다. 재시도 정책만 이 빈에서 가져다 쓰고 호출 경로는 변형 쪽에 둔다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-20`: 같은 행 집합에 신청을 넣지만 사용자 행을 FOR UPDATE 로 먼저 쥐는 별도 입구다. 비관적 락 변형으로만 호출한다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: invoke 가 부르는 입구를 Redis 락으로 감싸 같은 행 집합에 닿는다. 락 키를 AlertLockKey 로 만들어 불변식의 식별 열보다 넓고, 호출 결과가 획득 실패와 리스 부족 같은 상태로 갈라져 임계 구역 호출 한 번과 맞지 않는다.

정제 이력:
- iteration 1 fixture_gen FAIL: schema_violation×5
- iteration 2 fixture_refine UNMEASURED: compile×1
- iteration 3 fixture_refine UNMEASURED: compile×1
- 남은 위반 `compile` VersionGuardedSubscribeBenchTest: 게이트 JSON 이 나오지 않았다. 로그 꼬리:
[ERROR] /C:/Users/PC-220627-03/Desktop/project/task/architecture-thinking/.codex/skills/lock-benchmark-agent/runs/alert-kata-01/workspace/src/test/java/com/thinking/tennis/kata/AvailabilityRefreshBenchTest.java:[5,26] cannot find symbol
[ERROR]   symbol:   class BenchHarne

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-01 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21` |  |
| cand-01 | 불변식이 업무 규칙인가 | 추정 | 같은 코트·날짜·시간대의 알림 발송 작업은 한 번에 한 경로만 수행한다. 한 경로가 그 자원의 신청락과 빈자리락을 모두 쥐고 작업에 들어가 있는 동안 다른 경로는 같은 자원의 작업에 들어가지 못한다 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:20-20`, `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:21-23`, `src/main/java/com/thinking/tennis/kata/OrderedLockFacade.java:23-25` |  |
| cand-01 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-01.gates.i3.json` |  |
| cand-02 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트의 같은 날짜, 같은 시간대에 대해 가지는 진행 중 알림 신청은 많아야 하나다. 이미 진행 중인 신청이 있으면 새 신청을 만들지 않고 그것을 돌려준다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57` |  |
| cand-02 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-02.gates.i3.json` |  |
| cand-03 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27` |  |
| cand-03 | 불변식이 업무 규칙인가 | 추정 | 같은 코트와 같은 날짜의 빈자리 현황 갱신은 서로 겹치지 않는다. 갱신 한 건은 앞선 갱신이 모두 반영된 현황을 읽고 그 위에 자기 기록을 남긴다. 그래서 같은 코트와 같은 날짜에서 두 갱신이 같은 현황 판본을 읽은 기록은 남지 않는다. | `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:18-23`, `src/main/java/com/thinking/tennis/kata/AvailabilityLockKey.java:10-10`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:8-8` |  |
| cand-03 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-03.gates.i3.json` |  |
| cand-04 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54` |  |
| cand-04 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트의 같은 날짜, 같은 시간대에 대해 보유하는 감시 중 알림 신청은 하나다. | `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:23-23`, `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:41-41`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:8-8`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-19` |  |
| cand-04 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-04.gates.i3.json` |  |
| cand-05 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-24` |  |
| cand-05 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 한 코트의 한 날짜, 한 시간대에 대해 보유하는 알림 신청은 많아야 하나다. 같은 조건으로 다시 신청하면 새 신청을 만들지 않고 이미 지켜보고 있는 신청을 그대로 쓴다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:16-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-18` |  |
| cand-05 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-05.gates.i3.json` |  |

