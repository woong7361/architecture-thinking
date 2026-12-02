# 락 벤치마크 리포트 — run `alert-kata-02`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\alert-kata-02\workspace`
- 발견 세션 3개. 후보 2개가 들어가고 6개가 상한에 잘렸다.
- 픽스처 상태: FIXTURE_FAILED 1, READY 1
- 스코어카드 1개, 빈 칸 0개
- 상한에 걸린 자리: cand-01 FIXTURE_FAILED (refine_cap)
- 이 run 에서 탈락시킨 규칙: ['coordinate_absent', 'quote_mismatch']
- 탈락시킨 적 없는 규칙 (공허 후보): 17개. 여러 run 을 모아 다시 본다.
- 환경: database=mysql, database_version=8.4.8, isolation=REPEATABLE-READ, pool_size=40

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
- 불변식 (추정. 사람이 대조할 것): 한 사용자는 한 코트·날짜·시간대에 대기 중인 알림 신청을 하나만 갖는다. 끝난 신청은 이 셈에 들어가지 않으므로 같은 자리에 끝난 신청이 여러 건 남아 있어도 위반이 아니다.
- 확인 방법: check() 는 alert_subscriptions 에서 status = 'WATCHING' 인 행만 골라 (user_id, court_id, play_date, time_slot) 로 묶고, COUNT(*) > 1 인 묶음마다 COUNT(*) - 1 을 위반 건수로 더한다. 끝난 신청은 status 조건에서 빠진다. 임계 구역의 작업은 AlertService.subscribe 이고, 기존 신청 조회와 저장 사이가 보호받지 못하면 겹쳐 들어온 두 호출이 서로의 저장을 보지 못해 같은 자리에 두 건이 남는다. 한 자리는 한 건이 남으면 그 뒤 호출이 조회로 끝나므로, request 는 seq 를 16건씩 묶어 다음 시간대로 넘겨 회차 안에 비어 있는 자리가 계속 나오게 한다.
- 락 키: 불변식의 식별 열은 user_id + court_id + play_date + time_slot 네 개다. 실제로 잠기는 키는 이보다 넓다. 대상이 스스로 잡는 신청락은 court_id + play_date + time_slot 이라 user_id 가 없고, 빈자리락은 court_id + play_date 라 time_slot 까지 없다. 어댑터가 잠그는 key(request) 도 court_id 하나로 두어 그 넓이에 맞췄다. 넓게 두는 이유는 두 가지다. 대상이 이미 코트·날짜 하나에 하나인 빈자리락을 쥐고 있어 어댑터 키를 좁혀도 그 직렬화가 되돌려지지 않고, keyIndex 가 바꾸는 열만 키에 들어가야 격자의 충돌률이 실제 키 분할과 같아진다. 이 넓이가 함께 직렬화하는 무관 요청은 같은 코트·날짜의 다른 시간대를 다루는 호출, 곧 불변식 범위가 서로 다른 CALLS_PER_SLOT 묶음끼리다. 회차의 모든 호출은 사용자 한 명을 쓰므로 user_id 가 빠진 넓이가 이 무대에서 더 직렬화하는 요청은 없다.. keyIndex 가 바꾸는 열: court_id. 키의 식별 열도 court_id 하나이고 둘이 일치한다. request 는 keyIndex 로 court_id 만 바꾸고 user_id 와 play_date 는 회차 내내 상수이며, time_slot 은 seq 로만 바뀌므로 key(request) 에 넣지 않았다. 코드에서는 AlertLockKey.of 가 court_id 를 신청락 키 문자열에 넣고 AvailabilityLockKey.of 가 같은 열을 빈자리락 키에 넣으므로, 코트가 다르면 대상이 잡는 두 키와 어댑터 키가 모두 달라진다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:18-19`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:7-8`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:102-106`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:15-19`: findActive 와 save 를 같은 순서로 부르지만 사용자 행 잠금을 먼저 잡는 다른 전략이고, 이 픽스처의 invoke 가 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:16-23`: findActive 와 save 를 같은 순서로 부르지만 사용자 버전 비교로 충돌을 가리는 다른 전략이고, 이 픽스처의 invoke 가 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-43`: 낙관 시도를 재시도로 감싸는 자리다. 표에 닿는 호출은 감싼 시도의 것뿐이고, 이 픽스처의 invoke 가 이 재시도를 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-41`: 같은 신청락 키로 AlertService.subscribe 를 감싸지만 빈자리락은 잡지 않는 단일 락 경로이고, 이 픽스처의 invoke 가 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/LockPaths.java:11-41`: 두 키를 차례로 잡는 같은 절차이고 같은 두 키를 넘길 수 있지만, 발송 경로와 갱신 경로는 창구를 통해서만 잡으므로 이 함수를 부르는 운영 코드가 없다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertKataFixture.java:62-119`: 같은 행 집합을 지우고 세 전략으로 subscribe 를 부르는 다른 벤치마크 픽스처다. 카타의 테스트 클래스는 각자 컨테이너를 띄우므로 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/LockBenchmarkTest.java:126-126`: 그 다른 픽스처로 격자를 돌리는 테스트 클래스다. 자기 컨테이너를 띄우고 이 회차의 데이터베이스에 연결하지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:89-132`: 같은 행 집합을 지우고 AlertService.subscribe 의 중복 규칙과 끝난 신청 규칙을 단언하는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/LockComparisonTest.java:71-181`: 같은 행 집합을 지우고 비관과 낙관 전략으로 subscribe 를 부르는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertWorkDurationTest.java:107-159`: 같은 행 집합을 지우고 보유 구간의 작업 시간을 재며 subscribe 를 부르는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlFirstCallTest.java:91-104`: 같은 행 집합을 지우고 첫 획득의 임차를 확인하며 subscribe 를 부르는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlOverrunTest.java:113-275`: 같은 행 집합을 지우고 임차를 넘긴 보유자를 세워 subscribe 를 부르는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlUnderrunTest.java:115-214`: 같은 행 집합을 지우고 작업보다 짧은 임차로 subscribe 를 부르는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/RetryWaitCurveTest.java:77-123`: 같은 행 집합을 지우고 재시도 대기 곡선을 재며 subscribe 를 부르는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/RetryJitterComparisonTest.java:86-192`: 같은 행 집합을 지우고 지터 유무를 비교하며 subscribe 를 부르는 기존 테스트다. 자기 컨테이너에서 돌아 이 회차의 행에 닿지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/CrossResourceDeadlockTest.java:90-94`: 같은 두 경로를 반대 순서로 돌려 맞물림을 단언하는 기존 테스트다. 자기 컨테이너에서 돌고 이 회차와 함께 돌지 않는다.

정제 이력:
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine FAIL: coordinate_absent×8
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine FAIL: coordinate_absent×8
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine FAIL: coordinate_absent×8
- 남은 위반 `coordinate_absent` spec.out_of_scope[5]: 구간이 40줄을 넘는다: 62-119
- 남은 위반 `coordinate_absent` spec.out_of_scope[7]: 구간이 40줄을 넘는다: 89-132
- 남은 위반 `coordinate_absent` spec.out_of_scope[8]: 구간이 40줄을 넘는다: 71-181
- 남은 위반 `coordinate_absent` spec.out_of_scope[9]: 구간이 40줄을 넘는다: 107-159
- 남은 위반 `coordinate_absent` spec.out_of_scope[11]: 구간이 40줄을 넘는다: 113-275
- 남은 위반 `coordinate_absent` spec.out_of_scope[12]: 구간이 40줄을 넘는다: 115-214
- 남은 위반 `coordinate_absent` spec.out_of_scope[13]: 구간이 40줄을 넘는다: 77-123
- 남은 위반 `coordinate_absent` spec.out_of_scope[14]: 구간이 40줄을 넘는다: 86-192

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

- 상태: **READY** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 같은 사용자가 같은 코트와 같은 날짜와 같은 시간대로 낸 WATCHING 신청은 한 건을 넘지 않는다
- 확인 방법: status='WATCHING' 인 행을 user_id, court_id, play_date, time_slot 으로 묶어 COUNT(*) > 1 인 묶음을 가려내고, 묶음마다 한 건을 넘는 초과분을 더해 위반 건수로 돌려준다
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id. court_id 와 play_date 와 time_slot 은 고정값이므로 keyIndex 가 다르면 가리키는 행 집합도 겹치지 않는다
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/test/resources/schema.sql:15-15`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-20`: 같은 조회 후 저장 구간으로 같은 행 집합에 닿지만 사용자 행을 먼저 잠그는 변형이라 invoke 가 아니라 variant(PESSIMISTIC) 로만 불린다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:16-24`: 같은 행 집합에 닿지만 사용자 행의 판본을 올려 충돌을 감지하는 변형이라 invoke 가 아니라 variant(OPTIMISTIC) 로만 불린다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 행 집합에는 OptimisticSubscriptionAttempt 를 통해서만 닿고 재시도와 집계만 더하는 겉면이라 invoke 가 아니라 variant(OPTIMISTIC) 가 회차마다 새 인스턴스로 부른다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: AlertService.subscribe 를 분산 락으로 감싸 같은 행 집합에 닿지만 락 키가 코트와 날짜와 시간대뿐이어서 불변식의 식별 열보다 넓고, 빈으로 등록되지 않아 픽스처가 만들지 않는다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 신청락 키를 쥐는 운영 코드지만 잠근 구간의 작업이 호출자가 넘긴 단계일 뿐 표를 읽거나 쓰지 않아 WATCHING 행을 늘리거나 줄이지 못한다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 빈자리락을 쥔 뒤 신청락으로 올라서는 경로지만 잠근 구간에서 표를 읽거나 쓰지 않고, 만드는 신청락 키도 사용자를 가리지 않아 불변식의 식별 열보다 넓다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertKataFixture.java:61-98`: 같은 subscribe 경로를 감싸 같은 행 집합을 세고 회차 전에 같은 표를 지우고 다시 채우는 기존 픽스처지만, 이 픽스처가 고치지 않는 다른 벤치마크의 입력이며 그 테스트 클래스는 자기 데이터베이스 컨테이너를 따로 띄운다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/DispatchOrderBenchFixture.java:112-145`: 두 락 순서를 재는 다른 후보의 픽스처로 같은 표의 WATCHING 행을 세고 지우지만, 자기 테스트 클래스의 컨테이너 안에서만 돌고 이 회차와 행을 나눠 쓰지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:125-133`: 같은 불변식을 단언하는 카타 테스트로 WATCHING 행을 만들고 status 를 ENDED 로 바꾸기도 하지만, 자기 컨테이너의 데이터베이스를 써서 이 회차의 행에는 닿지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/LockComparisonTest.java:86-108`: 전략별 결과를 비교하는 카타 테스트로 회차마다 표를 지우고 같은 조건의 신청을 동시에 넣어 행을 만들지만, 자기 컨테이너의 데이터베이스를 쓰고 이 회차의 격자와 묶여 돌지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertWorkDurationTest.java:133-144`: 임계 구역의 작업 시간을 재는 카타 테스트로 표를 비우고 분산 락 경로로 행을 만들지만, 자기 컨테이너의 데이터베이스를 써서 이 회차의 행과 겹치지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/RetryWaitCurveTest.java:116-130`: 재시도 대기 곡선을 재는 카타 테스트로 회차마다 표를 지우고 같은 요청을 거듭 넣어 행을 만들지만, 자기 컨테이너의 데이터베이스를 써서 이 회차의 행과 겹치지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/RetryJitterComparisonTest.java:124-132`: 지터 유무를 비교하는 카타 테스트로 회차마다 표를 지우고 같은 요청을 거듭 넣어 행을 만들지만, 자기 컨테이너의 데이터베이스를 써서 이 회차의 행과 겹치지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlFirstCallTest.java:91-104`: 첫 호출의 락 임차를 보는 카타 테스트로 분산 락 경로를 통해 행을 만들지만, 자기 컨테이너의 데이터베이스를 써서 이 회차의 행과 겹치지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlOverrunTest.java:129-140`: 임차 시간을 넘긴 보유자를 보는 카타 테스트로 같은 조건의 신청을 분산 락 경로로 거듭 넣어 WATCHING 행을 만들지만, 자기 컨테이너의 데이터베이스를 써서 이 회차의 행과 겹치지 않는다
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlUnderrunTest.java:159-169`: 임차가 모자란 경우를 보는 카타 테스트로 같은 조건의 신청으로 WATCHING 행을 만들고 세기도 하지만, 자기 컨테이너의 데이터베이스를 써서 이 회차의 행과 겹치지 않는다

| 게이트 | 결과 | 상세 |
| --- | --- | --- |
| sequential | PASS | 10 keys invoked in sequence |
| breaks_at_full_conflict | PASS | 270 violations in 30 rounds |
| holds_at_zero_conflict | PASS | no violation in 30 rounds |

정제 이력:
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine FAIL: coordinate_absent×9
- iteration 3 fixture_refine PASS: 위반 없음
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine FAIL: coordinate_absent×9
- iteration 3 fixture_refine PASS: 위반 없음
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine FAIL: coordinate_absent×9
- iteration 3 fixture_refine PASS: 위반 없음

| 축 | 칸 | 근거 |
| --- | --- | --- |
| invariant_meaning | 3 | 불변식 "같은 사용자가 같은 코트와 같은 날짜와 같은 시간대로 낸 WATCHING 신청은 한 건을 넘지 않는다"가 깨지면 한 사용자가 한 자리에 대해 알림을 중복으로 받는다. 운영자로서 장애로 보고할 상태이고, 행 수 같은 구현 세부가 아니다. 규칙을 적은 좌표가 evidence 에 있다. AlertService 16-18 의 "findActive(command).orElseGet(() -> repository.save(...))" 가 기존 WATCHING 신청이 없을 때만 새로 적는다는 약속 그 자체이고, AlertRepository:16 findActive 의 조회가 user_id·court_id·play_date·time_slot 과 status 로 범위를 맞춘다. 범위도 넓거나 좁지 않다. 다음 칸은 서지 않는다. 규칙이 허용하는 예외의 좌표가 evidence 에 없다. invariant_check 가 status='WATCHING' 으로 걸러 ENDED 행의 중복은 허용하지만, 운영 코드에서 status 를 적는 자리는 AlertSubscription:35 의 WATCHING 하나뿐이고 다른 상태로 옮기는 규칙을 말하는 좌표가 evidence 에 들어 있지 않다. 인용된 schema.sql:15 의 idx_active_lookup 은 유일 제약이 아닌 조회용 인덱스라 예외를 말하지 않는다. |
| boundary | 4 | 넘겨받은 좌표 네 개를 하나씩 본다. AlertService:14 @Transactional 과 AlertRepository:57 persist 는 invoke 가 부르는 service.subscribe → findActive/save 구간 안에 있고 evidence 에도 같은 좌표가 인용돼 있다. AlertRepository:34 lockUserForUpdate 는 PessimisticAlertService:16 이 유일한 호출자이고 그 범위 14-20 이 out_of_scope 에 "사용자 행을 먼저 잠그는 변형이라 invoke 가 아니라 variant(PESSIMISTIC) 로만 불린다"는 이유와 함께 적혀 있다. AlertRepository:38 currentUserVersion 은 OptimisticSubscriptionAttempt:17 이 유일한 호출자이고 그 범위 16-24 가 out_of_scope 에 variant(OPTIMISTIC) 전용이라는 이유와 함께 적혀 있다. 두 메서드는 kata_users 를 읽고 잠그는 자리여서 WATCHING 행 집합을 늘리거나 줄이지 못한다. 어느 쪽도 아닌 좌표가 남지 않는다. |
| key_scope | 4 | 픽스처 key(request) 가 "request.userId() + \"|\" + request.courtId() + \"|\" + request.playDate() + \"|\" + request.timeSlot()" 로, 명세 lock_key 의 네 열과 같고 invariant_check 의 GROUP BY user_id, court_id, play_date, time_slot 과도 같다. 식별 열을 빠뜨리지 않으므로 키가 갈려도 같은 불변식 범위에 드는 요청은 없고, 불변식보다 넓지도 않아 적히지 않은 무관 요청 직렬화도 없다. 여기서 한 칸 더 선다. 명세 key_index_changes 가 "user_id. court_id 와 play_date 와 time_slot 은 고정값"이라고 적었고, 코드에서 request(keyIndex, seq) 가 new SubscribeCommand(userId(keyIndex), COURT_ID, PLAY_DATE, TIME_SLOT) 를 돌려주며 userId(keyIndex) 가 keyIndex + 1L, 나머지 셋은 COURT_ID=10, PLAY_DATE=2026-10-10, TIME_SLOT="09:00-10:00" 상수다. 회차 안에서 키를 가르는 열은 keyIndex 가 바꾸는 user_id 뿐이고, 그래서 keyIndex 가 다르면 키도 행 집합도 겹치지 않는다. |

#### 스코어카드

- 커버리지: 기대 48칸, 측정 48칸, 빈 칸 0개, 통과
- 실격 (불변식 위반): NONE

##### 경합 2, 충돌율 0.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 5.756 | 8.222 | 14.398 | — | 268.807 | 0.7% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| OPTIMISTIC | 10.880 | 14.179 | 21.236 | — | 55.937 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 9.120 | 13.965 | 19.571 | — | 23.736 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 10.205 | 14.626 | 20.071 | — | 26.579 | 0.0% | — | 7.6% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 8.981 | 13.306 | 17.730 | — | 28.826 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 9.354 | 13.254 | 19.504 | — | 34.665 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE              █▃        n=300
OPTIMISTIC         █▁       n=300
PESSIMISTIC        █        n=300
REDIS              █        n=300
REENTRANT_LOCK    ▁█        n=300
SYNCHRONIZED       █        n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → SYNCHRONIZED → PESSIMISTIC → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 0.1

설계 충돌율은 0.0이다. 요청 2건의 0.1는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 8.668 | 13.835 | 23.309 | — | 54.581 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| OPTIMISTIC | 10.655 | 14.750 | 21.715 | — | 28.003 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 9.135 | 13.679 | 20.440 | — | 41.569 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 10.038 | 13.962 | 18.724 | — | 26.483 | 0.0% | — | 5.2% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 9.054 | 13.204 | 18.324 | — | 673.385 | 0.7% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 8.962 | 13.446 | 18.991 | — | 22.366 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █▁       n=300
OPTIMISTIC         █▁       n=300
PESSIMISTIC        █▁       n=300
REDIS              █        n=300
REENTRANT_LOCK    ▁█        n=300
SYNCHRONIZED      ▁█        n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REDIS → SYNCHRONIZED → PESSIMISTIC → OPTIMISTIC → REENTRANT_LOCK → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 0.5

설계 충돌율은 0.0이다. 요청 2건의 0.5는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 8.842 | 13.323 | 20.406 | — | 50.405 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| OPTIMISTIC | 10.618 | 13.919 | 20.347 | — | 26.491 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 9.553 | 13.401 | 18.321 | — | 24.493 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 9.886 | 13.631 | 19.755 | — | 33.838 | 0.0% | — | 5.7% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 9.124 | 13.088 | 18.479 | — | 27.050 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 8.872 | 13.379 | 18.609 | — | 32.263 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █▁       n=300
OPTIMISTIC         █        n=300
PESSIMISTIC        █        n=300
REDIS              █        n=300
REENTRANT_LOCK     █        n=300
SYNCHRONIZED      ▁█        n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK → SYNCHRONIZED → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 1.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 8.140 | 13.301 | 19.191 | — | 31.395 | 0.0% | — | — | 100.0% | 0.0% | 0.0% | 150 | 표본 부족 p99 |
| OPTIMISTIC | 10.505 | 18.297 | 25.815 | — | 29.858 | 0.0% | — | 35.6% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 8.467 | 11.274 | 15.042 | — | 32.808 | 0.0% | — | — | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 8.951 | 14.415 | 21.948 | — | 53.523 | 0.0% | — | 52.5% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 8.462 | 11.023 | 14.051 | — | 17.897 | 0.0% | — | 45.6% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 8.704 | 11.493 | 15.360 | — | 20.784 | 0.0% | — | 45.3% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █        n=300
OPTIMISTIC         ██       n=300
PESSIMISTIC       ▂█        n=300
REDIS             ▁█▁       n=300
REENTRANT_LOCK    ▃█        n=300
SYNCHRONIZED      ▂█        n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC → SYNCHRONIZED → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 14.637 | 28.288 | 64.283 | — | 180.346 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| OPTIMISTIC | 13.544 | 25.460 | 34.005 | — | 36.679 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 13.060 | 25.206 | 35.713 | — | 40.815 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 12.618 | 22.961 | 27.496 | — | 28.069 | 0.0% | — | 4.6% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 12.296 | 21.127 | 26.713 | — | 30.415 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 13.896 | 22.669 | 34.935 | — | 756.801 | 3.3% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▁█       n=300
OPTIMISTIC         ▁█       n=300
PESSIMISTIC        ▁█       n=300
REDIS              ▃█       n=300
REENTRANT_LOCK     ▄█       n=300
SYNCHRONIZED       ▃█       n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → REDIS → OPTIMISTIC → PESSIMISTIC → SYNCHRONIZED → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.1

설계 충돌율은 0.0이다. 요청 10건의 0.1는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 10.686 | 21.617 | 28.730 | — | 29.850 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| OPTIMISTIC | 12.604 | 24.644 | 29.411 | — | 30.673 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 14.998 | 23.676 | 64.360 | — | 65.004 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 12.417 | 23.764 | 28.812 | — | 29.304 | 0.0% | — | 4.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 13.427 | 20.997 | 28.422 | — | 29.379 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 12.680 | 21.922 | 25.808 | — | 28.274 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▃█       n=300
OPTIMISTIC         ▁█       n=300
PESSIMISTIC        ▂█▁      n=300
REDIS              ▁█       n=300
REENTRANT_LOCK     ▄█       n=300
SYNCHRONIZED       ▂█       n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REENTRANT_LOCK → REDIS → OPTIMISTIC → PESSIMISTIC → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.5

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 12.423 | 22.327 | 26.881 | — | 29.061 | 0.0% | — | — | 50.0% | 0.0% | 0.0% | 120 | 표본 부족 p99 |
| OPTIMISTIC | 15.390 | 27.657 | 68.746 | — | 80.629 | 0.0% | — | 46.2% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 12.338 | 21.767 | 27.471 | — | 31.989 | 0.0% | — | — | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 12.827 | 23.110 | 44.775 | — | 53.784 | 0.0% | — | 51.5% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 11.610 | 19.208 | 25.107 | — | 27.973 | 0.0% | — | 41.2% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 12.578 | 20.044 | 27.561 | — | 32.877 | 0.0% | — | 39.8% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▂█       n=300
OPTIMISTIC         ▁█▃      n=300
PESSIMISTIC        ▄█       n=300
REDIS              ▄█       n=300
REENTRANT_LOCK     █▅       n=300
SYNCHRONIZED       ██       n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC → SYNCHRONIZED → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 1.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 13.817 | 23.102 | 29.276 | — | 31.326 | 0.0% | — | — | 100.0% | 0.0% | 0.0% | 270 | 표본 부족 p99 |
| OPTIMISTIC | 12.060 | 68.599 | 78.679 | — | 84.690 | 0.0% | — | 88.1% | 100.0% | 90.0% | 50.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 10.791 | 17.861 | 23.322 | — | 28.299 | 0.0% | — | — | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 8.991 | 38.315 | 64.765 | — | 71.035 | 0.0% | — | 92.1% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 8.602 | 17.512 | 24.750 | — | 27.754 | 0.0% | — | 85.9% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 8.929 | 18.697 | 26.966 | — | 30.654 | 0.0% | — | 85.8% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▁█       n=300
OPTIMISTIC         ▁▂█      n=300
PESSIMISTIC        █▃       n=300
REDIS              ▃█▅      n=300
REENTRANT_LOCK    ▁█▅       n=300
SYNCHRONIZED       █▆       n=300
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK → SYNCHRONIZED → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

#### 해석

- 상태: **READY** (iteration 3)
- claim-01: 프로필 지점에 가장 가까운 경합 2 구역에서 다중 인스턴스 후보 세 전략의 p95 최저는 충돌율 0.0 칸에서 PESSIMISTIC 19.5707ms, 충돌율 0.1 칸에서 REDIS 18.7237ms로 서로 바뀌고, 두 칸의 여섯 값은 모두 18.7237ms와 21.7148ms 사이에 모여 있다.
  - PESSIMISTIC c2 r0.0 p95=19.5707
  - REDIS c2 r0.0 p95=20.0711
  - OPTIMISTIC c2 r0.0 p95=21.2361
  - REDIS c2 r0.1 p95=18.7237
  - PESSIMISTIC c2 r0.1 p95=20.4397
  - OPTIMISTIC c2 r0.1 p95=21.7148
  - 표시: environment, sample
- claim-02: 경합이 10으로 오르면 충돌율 0.0과 0.1 두 칸 모두에서 REDIS의 p95가 27.496ms와 28.8125ms로 최저이고, PESSIMISTIC은 35.713ms와 64.3599ms, OPTIMISTIC은 34.0048ms와 29.4113ms다.
  - REDIS c10 r0.0 p95=27.4960
  - PESSIMISTIC c10 r0.0 p95=35.7130
  - OPTIMISTIC c10 r0.0 p95=34.0048
  - REDIS c10 r0.1 p95=28.8125
  - PESSIMISTIC c10 r0.1 p95=64.3599
  - OPTIMISTIC c10 r0.1 p95=29.4113
  - 표시: environment, sample
- claim-03: 충돌율 0.5부터는 두 경합 수 모두에서 PESSIMISTIC의 p95가 REDIS보다 낮아, 경합 10에서 27.4708ms 대 44.7753ms와 23.3223ms 대 64.7651ms, 경합 2에서 18.3214ms 대 19.7553ms와 15.0422ms 대 21.9485ms다.
  - PESSIMISTIC c10 r0.5 p95=27.4708
  - REDIS c10 r0.5 p95=44.7753
  - PESSIMISTIC c10 r1.0 p95=23.3223
  - REDIS c10 r1.0 p95=64.7651
  - PESSIMISTIC c2 r0.5 p95=18.3214
  - REDIS c2 r0.5 p95=19.7553
  - PESSIMISTIC c2 r1.0 p95=15.0422
  - REDIS c2 r1.0 p95=21.9485
  - 표시: environment, sample
- claim-04: OPTIMISTIC의 실패는 경합 10과 충돌율 1.0이 겹친 한 칸에서만 실패율 0.5로 나타나고, 충돌율을 0.5와 0.1로 내린 같은 경합의 두 칸과 경합을 2로 내린 같은 충돌율의 칸은 모두 0.0이며 같은 칸의 REDIS와 PESSIMISTIC도 0.0이므로, 실패율이 0에서 갈라지는 조건은 경합 10과 충돌율 1.0이 함께 성립하는 지점이다.
  - OPTIMISTIC c10 r1.0 failure_rate=0.5000
  - OPTIMISTIC c10 r0.5 failure_rate=0.0000
  - OPTIMISTIC c10 r0.1 failure_rate=0.0000
  - OPTIMISTIC c2 r1.0 failure_rate=0.0000
  - REDIS c10 r1.0 failure_rate=0.0000
  - PESSIMISTIC c10 r1.0 failure_rate=0.0000
  - 표시: environment, sample
- claim-08: 경합 10에서 OPTIMISTIC의 대기 비중은 충돌율 0.0의 0.0에서 0.5의 0.4625, 1.0의 0.8812로 오르고 대기 p50은 0.0ms와 0.0ms에서 63.9917ms로 뛰며, 경합을 2로 내린 충돌율 1.0 칸의 대기 비중은 0.3558에 머문다.
  - OPTIMISTIC c10 r0.0 wait_share=0.0000
  - OPTIMISTIC c10 r0.5 wait_share=0.4625
  - OPTIMISTIC c10 r1.0 wait_share=0.8812
  - OPTIMISTIC c10 r0.0 wait_p50=0.0000
  - OPTIMISTIC c10 r0.5 wait_p50=0.0000
  - OPTIMISTIC c10 r1.0 wait_p50=63.9917
  - OPTIMISTIC c2 r1.0 wait_share=0.3558
  - 표시: environment, sample
- claim-05: NONE은 충돌율이 오를 때 불변식을 어겨 경합 2의 충돌율 1.0에서 위반 150건, 경합 10의 충돌율 0.5에서 120건, 충돌율 1.0에서 270건을 낸다.
  - NONE c2 r1.0 violations=150
  - NONE c10 r0.5 violations=120
  - NONE c10 r1.0 violations=270
  - 표시: sample
- claim-06: 예산 초과율이 0이 아닌 칸은 셋뿐이고 세 칸 모두 max가 예산 200ms를 넘어, SYNCHRONIZED 경합 10 충돌율 0.0은 max 756.8009ms에 초과율 0.0333, REENTRANT_LOCK 경합 2 충돌율 0.1은 max 673.3851ms에 0.0067, NONE 경합 2 충돌율 0.0은 max 268.8065ms에 0.0067이다.
  - SYNCHRONIZED c10 r0.0 max=756.8009
  - SYNCHRONIZED c10 r0.0 over_budget_rate=0.0333
  - REENTRANT_LOCK c2 r0.1 max=673.3851
  - REENTRANT_LOCK c2 r0.1 over_budget_rate=0.0067
  - NONE c2 r0.0 max=268.8065
  - NONE c2 r0.0 over_budget_rate=0.0067
  - 표시: environment, sample, single_jvm
- claim-09: 예산을 넘긴 칸의 지연은 락 대기에서 오지 않아, SYNCHRONIZED 경합 10 충돌율 0.0의 대기 p95는 0.0013ms에 대기 비중 0.0이고 REENTRANT_LOCK 경합 2 충돌율 0.1의 대기 p95는 0.0008ms에 대기 비중 0.0이다.
  - SYNCHRONIZED c10 r0.0 wait_p95=0.0013
  - SYNCHRONIZED c10 r0.0 wait_share=0.0000
  - REENTRANT_LOCK c2 r0.1 wait_p95=0.0008
  - REENTRANT_LOCK c2 r0.1 wait_share=0.0000
  - 표시: environment, sample, single_jvm
- claim-07: 다중 인스턴스 후보 세 전략에서 max가 가장 긴 네 칸은 OPTIMISTIC 경합 10 충돌율 1.0의 84.6903ms와 충돌율 0.5의 80.6286ms, REDIS 경합 10 충돌율 1.0의 71.0353ms, PESSIMISTIC 경합 10 충돌율 0.1의 65.0043ms이고, 네 칸의 max가 모두 예산 200ms 아래여서 예산 초과율이 0.0이다.
  - OPTIMISTIC c10 r1.0 max=84.6903
  - OPTIMISTIC c10 r1.0 over_budget_rate=0.0000
  - OPTIMISTIC c10 r0.5 max=80.6286
  - OPTIMISTIC c10 r0.5 over_budget_rate=0.0000
  - REDIS c10 r1.0 max=71.0353
  - REDIS c10 r1.0 over_budget_rate=0.0000
  - PESSIMISTIC c10 r0.1 max=65.0043
  - PESSIMISTIC c10 r0.1 over_budget_rate=0.0000
  - 표시: environment, sample

**권장: REDIS**
- 한정 조건: contention, conflict_rate, instances, environment
- 근거 주장: claim-01, claim-02, claim-03, claim-04, claim-05, claim-07, claim-08
- 치르는 것: 충돌율이 0.5 이상으로 올라가는 구역에서 PESSIMISTIC보다 p95가 길어지는 것을 치르고, 충돌이 관측되지 않은 경합 2 충돌율 0.1 칸에서도 락 왕복 대기 p50 0.6953ms를 상시 지불하며, 격자가 재지 않은 외부 구성 요소를 하나 더 운영해야 한다.

**일반론과 어긋난 칸.** 일반론: 같은 키에 충돌이 많아지면 직렬화가 심해져 응답 지연이 올라간다.
- SYNCHRONIZED c2 r0.0 p95=19.5036
- SYNCHRONIZED c2 r1.0 p95=15.3602
- SYNCHRONIZED c2 r1.0 wait_p95=12.7894
- SYNCHRONIZED c2 r1.0 wait_share=0.4531
- SYNCHRONIZED c2 r1.0 observed_conflict=0.5000
- SYNCHRONIZED c2 r1.0 failure_rate=0.0000
- PESSIMISTIC c2 r0.0 p95=19.5707
- PESSIMISTIC c2 r1.0 p95=15.0422
- REENTRANT_LOCK c2 r0.0 p95=17.7297
- REENTRANT_LOCK c2 r1.0 p95=14.0507
- REDIS c10 r0.0 p95=27.4960
- REDIS c10 r1.0 p95=64.7651
- OPTIMISTIC c10 r0.0 p95=34.0048
- OPTIMISTIC c10 r1.0 p95=78.6793
- 이 조건에서 왜 그런가: 대기 분포는 충돌이 실제로 생겼음을 보여 준다. 경합 2, 충돌율 1.0의 SYNCHRONIZED 칸은 observed_conflict 0.5, wait_p95 12.7894ms, 대기 비중 0.4531로 응답의 절반 가까이가 락 대기다. 그런데도 같은 칸의 p95는 15.3602ms로, 대기가 사실상 0인 충돌율 0.0 칸의 19.5036ms보다 낮다. 충돌한 요청은 선행 요청이 이미 만든 행을 찾아 조회만 하고 끝나므로 임계 구역에서 치르는 쓰기가 사라지고, 줄어든 작업량이 늘어난 대기보다 크다. 실패율은 충돌율 1.0 칸에서도 0.0이라 이 이득이 요청을 떨어뜨려 얻은 것은 아니다. 같은 역전이 PESSIMISTIC의 19.5707ms에서 15.0422ms로, REENTRANT_LOCK의 17.7297ms에서 14.0507ms로 반복된다.
- 일반론이 참이 되는 조건: 충돌이 임계 구역의 작업을 줄여 주지 않는 전략에서는 일반론이 그대로 참이다. 경합 10의 REDIS는 충돌율 0.0의 p95 27.496ms에서 충돌율 1.0의 64.7651ms로, 같은 경합의 OPTIMISTIC은 34.0048ms에서 78.6793ms로 오른다. 락 왕복이나 재시도가 충돌마다 일을 더 만들기 때문이다. 조회가 쓰기를 대신하지 못해 충돌한 요청도 끝까지 써야 하는 작업에서도 마찬가지다.

한계:
- 프로필 지점인 경합 3은 격자에 없다. 경합 2와 경합 10 칸 사이에서 읽은 결론이다.
- 프로필에 가장 가까운 경합 2 구역에서 p95 최저 전략이 충돌율 0.0과 0.1 사이에 PESSIMISTIC과 REDIS로 바뀌고 두 칸의 값이 18.7237ms와 21.7148ms 사이에 모여 있다. 이 구역의 순위는 이 측정으로 가리지 못했고, 권장은 경합이 오르고 충돌율이 낮게 머무는 방향의 칸에서 갈린다.
- 권장이 뒤집히는 조건은 충돌율 0.5다. claim-03의 네 칸에서 두 경합 수 모두 PESSIMISTIC의 p95가 낮으므로, 같은 키의 충돌 비율이 그 선을 넘는 쪽으로 움직이면 다시 고른다.
- OPTIMISTIC을 후보에서 내리는 조건은 경합 10과 충돌율 1.0이 함께 성립하는 지점이다. 두 축 가운데 하나만 낮아진 이웃 칸에서는 실패율이 0.0이므로, 한 축만 보고 이 전략을 가를 수 없다.
- 예산 초과는 p95가 아니라 max가 200ms를 넘은 칸에서만 나타났다. 후보 세 전략의 max는 모든 칸에서 84.6903ms 이하이므로 이 격자 안에서는 예산으로 셋을 가릴 수 없고, max가 예산을 넘는 구간에 들어가면 순위가 다시 갈린다.
- 경합 30은 프로필이 최악으로 가정한 값이고 격자 밖이다. 경합 10까지만 측정했으므로 그 지점의 순위는 알 수 없다.
- 프로필이 전제한 인스턴스 2는 격자 어디에서도 측정되지 않았다. 인스턴스가 둘일 때 REDIS가 치르는 락 왕복과 네트워크 비용은 이 표에 없다.
- 무대가 단일 JVM이므로 SYNCHRONIZED와 REENTRANT_LOCK의 값은 인스턴스 둘 이상을 전제한 프로필로 옮길 수 없고, 후보에서 뺐다.
- 지연과 처리량의 절대값은 이 하드웨어와 컨테이너와 MySQL 8.4.8, REPEATABLE-READ, 풀 40에서 나온 값이라 다른 환경으로 옮길 수 없다. 전략 사이의 상대 순서만 읽는다.
- 불변식 판정은 추정이다. 위반 0으로 기록된 칸이 그 전략의 안전을 증명하지는 않는다.
- 48칸 전부에서 p99와 tail_ratio가 표본 부족으로 비어 있다. 꼬리 순위는 예산 초과율과 p95와 max까지만 매길 수 있고 p99로는 확인하지 못했다.
- runs가 1이라 칸별 산포를 측정하지 못했다. spread_pct가 모두 0.0인 것은 산포가 작다는 뜻이 아니라 반복이 없었다는 뜻이다.
- 경합 2의 충돌율 0.1과 0.5 칸은 모든 전략에서 observed_conflict가 0.0이고 경합 10의 충돌율 0.0과 0.1 칸도 0.0이다. 권장의 근거가 된 저충돌 칸은 설계한 충돌이 실현되지 않은 상태의 측정에 가깝다.
- 충돌율 1.0 칸에서도 observed_conflict는 경합 2에서 0.5, 경합 10에서 0.9로 설계값에 못 미친다.
- OPTIMISTIC의 실패율 0.5는 반복 없는 한 번의 측정이고, 실패 150건이 모두 재시도 소진이다. 이 열화가 재현되는지는 확인하지 못했다.
- PESSIMISTIC이 경합 10, 충돌율 0.1에서 보인 p95 64.3599ms와 최저 라운드 처리량 153.5766rps는 반복 없는 한 번의 측정이므로, 이 칸의 열화가 재현되는지 확인하지 못했다.

| 축 | 대상 | 칸 | 근거 |
| --- | --- | --- | --- |
| inference | claim-01 | 4 | 인용한 여섯 칸이 모두 결론 방향이다. 경합 2 충돌율 0.0에서 PESSIMISTIC p95 19.5707 < REDIS 20.0711 < OPTIMISTIC 21.2361, 충돌율 0.1에서 REDIS 18.7237 < PESSIMISTIC 20.4397 < OPTIMISTIC 21.7148로 최저가 실제로 바뀌고 여섯 값이 18.7237과 21.7148 사이에 든다. 반대 칸인 경합 2 충돌율 0.5의 PESSIMISTIC 18.3214 대 REDIS 19.7553, 충돌율 1.0의 15.0422 대 21.9485는 순위가 더 이상 흔들리지 않는 칸인데, 한계 항목이 충돌율 0.5를 순위가 갈리는 선으로 지목해 이 칸들을 결론 밖으로 정확히 밀어냈다. 반대 칸 REDIS·PESSIMISTIC 경합 2 충돌율 0.1의 observed_conflict 0.0도 한계 항목에 적혀 있어 저충돌 칸의 성격을 숨기지 않았다. |
| inference | claim-02 | 4 | 경합 10 충돌율 0.0에서 REDIS p95 27.496 < OPTIMISTIC 34.0048 < PESSIMISTIC 35.713, 충돌율 0.1에서 28.8125 < 29.4113 < 64.3599로 인용 칸이 결론을 받친다. 반대 칸 경합 10 충돌율 0.1의 p90은 REDIS 26.5819 < PESSIMISTIC 29.9391, 같은 칸 최저 라운드 처리량은 PESSIMISTIC 153.5766으로 REDIS 340.9478보다 낮아 같은 방향이다. 순위가 반대가 되는 두 칸인 경합 10 충돌율 0.5의 REDIS 44.7753 대 PESSIMISTIC 27.4708과 경합 2 충돌율 0.0의 REDIS 20.0711 대 PESSIMISTIC 19.5707은 각각 충돌율 0.5와 경합 2 구역으로 한계 항목이 지목해 둔 조건이다. 반대 칸 REDIS 경합 10 충돌율 0.0과 0.1의 observed_conflict 0.0은 결론을 뒤집지 않고 한계 항목에 그대로 적혔다. |
| inference | claim-03 | 4 | 인용한 네 쌍 전부에서 PESSIMISTIC p95가 낮다. 경합 10 충돌율 0.5는 27.4708 대 44.7753, 충돌율 1.0은 23.3223 대 64.7651, 경합 2 충돌율 0.5는 18.3214 대 19.7553, 충돌율 1.0은 15.0422 대 21.9485다. 반대 칸인 경합 10 충돌율 0.1의 p90 PESSIMISTIC 29.9391 대 REDIS 26.5819는 충돌율 0.5 아래 구역이라 이 주장이 선을 그은 범위 밖이고, 그 선 자체가 결론이 뒤집히는 조건으로 제시됐다. 반대 칸 경합 2 충돌율 0.5의 observed_conflict가 두 전략 모두 0.0이고 충돌율 1.0에서도 0.5에 그치는 점은 p95 대소 방향을 바꾸지 않으며 한계 항목에 적혀 있다. |
| inference | claim-04 | 4 | 인용 칸 OPTIMISTIC 경합 10 충돌율 1.0의 failure_rate 0.5 대비 같은 전략의 경합 10 충돌율 0.5와 0.1, 경합 2 충돌율 1.0이 모두 0.0이고 같은 칸의 REDIS·PESSIMISTIC도 0.0이다. 반대 칸을 봐도 방향이 유지된다. OPTIMISTIC 경합 10 충돌율 0.5는 observed_conflict 0.4에 wait_p95 58.841로 충돌과 대기가 이미 큰데 failure_rate 0.0이고, 경합 2 충돌율 1.0은 observed_conflict 0.5인데도 0.0이다. 두 축 가운데 하나만 낮아진 칸에서 실패가 사라지는 지점을 경합 10과 충돌율 1.0의 교차로 지목했다. |
| inference | claim-08 | 4 | OPTIMISTIC 경합 10의 wait_share가 충돌율 0.0의 0.0, 0.5의 0.4625, 1.0의 0.8812로 오르고 wait_p50은 0.0과 0.0에서 63.9917로 바뀐다. 반대 칸 경합 10 충돌율 0.5의 wait_p95 58.841은 중앙값이 0.0인 칸에서도 꼬리 대기가 이미 크다는 뜻이지만, 주장이 같은 칸의 wait_share 0.4625를 함께 인용해 대기를 숨기지 않았다. 경합 2 충돌율 1.0의 wait_share 0.3558을 대조해 경합 축이 낮을 때 비중이 오르지 않는 지점을 지목했다. 다만 반대 칸 경합 10 충돌율 1.0의 failure_rate 0.5와 경합 2 충돌율 1.0의 observed_conflict 0.5 대 경합 10의 0.9는 대기 분포 비교에 실패와 실현 충돌 차이가 섞여 있음을 보여 주며 주장 문장에는 반영되지 않았다. |
| inference | claim-05 | 3 | 인용 칸 NONE 경합 2 충돌율 1.0의 violations 150, 경합 10 충돌율 0.5의 120, 충돌율 1.0의 270이 결론 방향이고, 반대 칸 NONE 경합 2 충돌율 0.5의 violations 0도 낮은 충돌율에서 위반이 없다는 같은 방향이다. 다음 칸으로 못 간 자리는 조건 지목이다. 반대 칸 NONE 경합 2 충돌율 1.0, 경합 10 충돌율 0.5와 1.0의 observed_conflict가 모두 0.0이어서 표 안에 위반이 시작되는 선을 가리킬 충돌 신호가 없고, 주장 문장은 경합 10이 충돌율 0.5에서 이미 깨지고 경합 2는 1.0에서만 깨진다는 경계를 조건으로 적지 않고 칸 나열로만 두었다. |
| inference | claim-06 | 3 | 인용한 세 칸이 모두 max가 200을 넘고 초과율이 0이 아니다. SYNCHRONIZED 경합 10 충돌율 0.0은 756.8009에 0.0333, REENTRANT_LOCK 경합 2 충돌율 0.1은 673.3851에 0.0067, NONE 경합 2 충돌율 0.0은 268.8065에 0.0067이다. 반대 칸도 같은 방향이다. SYNCHRONIZED 경합 10 충돌율 0.1은 max 28.2741에 초과율 0.0, REENTRANT_LOCK 경합 2 충돌율 0.0과 0.5는 max 28.8263과 27.0499, NONE 경합 2 충돌율 0.1은 54.5806이다. 같은 칸의 최저 라운드 처리량 13.2126, 2.9699, 7.4391도 그 칸에서만 멈춤이 있었음을 받친다. 다음 칸은 조건 지목에서 멈췄다. 초과가 생긴 세 칸이 경합 2와 10, 충돌율 0.0과 0.1에 흩어져 있어 어느 축의 어느 값부터 바뀌는지를 표에서 가리지 못했고 주장도 그 점을 조건으로 적지 않았다. |
| inference | claim-09 | 3 | 인용 칸 SYNCHRONIZED 경합 10 충돌율 0.0의 wait_p95 0.0013과 wait_share 0.0, REENTRANT_LOCK 경합 2 충돌율 0.1의 wait_p95 0.0008과 wait_share 0.0이 결론 방향이다. 반대 칸도 같은 방향으로 더 세게 받친다. REENTRANT_LOCK 경합 2 충돌율 0.5는 wait_p95 0.0008로 같은데 초과율 0.0이고, SYNCHRONIZED 경합 10 충돌율 0.1은 wait_p95 0.0001에 초과율 0.0, 같은 전략 경합 10 충돌율 1.0은 wait_share 0.858인데도 초과율 0.0이다. 대기가 커진 칸에서 초과가 없다는 반대 칸이 결론을 거스르지 않는다. 다음 칸은 조건 지목에서 멈췄다. 대기가 초과를 만드는 칸이 표에 없는데도 어느 조건에서 이 결론이 뒤집히는지를 적지 않았다. |
| inference | claim-07 | 3 | 인용한 네 칸의 max 84.6903, 80.6286, 71.0353, 65.0043이 모두 예산 200 아래이고 네 칸의 초과율이 0.0이다. 반대 칸 PESSIMISTIC 경합 10 충돌율 0.0의 max 40.8154와 충돌율 0.5의 31.9892도 예산 아래라 같은 방향이다. 다음 칸으로 못 간 자리는 둘이다. 반대 칸 PESSIMISTIC 경합 10 충돌율 0.1의 최저 라운드 처리량 153.5766은 그 칸의 max 65.0043이 이웃 칸과 동떨어진 한 번의 열화임을 보여 주는데 주장 문장에 붙지 않았고, 반대 칸 OPTIMISTIC 경합 10 충돌율 1.0의 failure_rate 0.5는 max 84.6903이 요청 절반이 재시도 소진으로 떨어진 칸의 값임을 뜻하는데 예산 안이라는 서술에 반영되지 않았다. 순위가 갈리는 조건도 max가 예산을 넘는 구간이라는 표 밖 서술로만 남았다. |
| scope | — | 4 | 네 조건이 모두 권장과 한계 서술에 반영됐다. 경합 수는 프로필 지점 경합 3이 격자에 없고 경합 2와 10 칸 사이에서 읽은 결론이라는 서술과 경합 30이 격자 밖이라는 서술로 붙었다. 충돌율은 권장이 뒤집히는 선이 0.5라는 서술과 gives_up의 충돌율 0.5 이상 구역에서 PESSIMISTIC보다 p95가 길어진다는 문장으로 붙었다. 인스턴스 수는 무대가 단일 JVM이므로 SYNCHRONIZED와 REENTRANT_LOCK 값을 옮길 수 없어 후보에서 뺐다는 서술과 인스턴스 2가 격자 어디에서도 측정되지 않아 REDIS의 락 왕복과 네트워크 비용이 표에 없다는 서술로 결론에 붙었다. 환경 종속은 지연과 처리량의 절대값이 이 하드웨어와 컨테이너와 MySQL 8.4.8, REPEATABLE-READ, 풀 40에서 나온 값이라 옮길 수 없고 전략 사이 상대 순서만 읽는다는 문장으로 붙었다. 어느 조건도 적혀만 있고 비어 있지 않다. |
| divergence | — | 4 | 지목한 칸이 일반론과 반대 방향이다. SYNCHRONIZED 경합 2의 p95가 충돌율 0.0의 19.5036에서 충돌율 1.0의 15.3602로 내려간다. 메커니즘이 측정값에 걸려 있다. 같은 칸의 observed_conflict 0.5와 wait_p95 12.7894, wait_share 0.4531이 충돌과 대기가 실제로 생겼음을 보여 주고, failure_rate 0.0이 이 이득이 요청을 떨어뜨려 얻은 것이 아님을 받치며, 충돌한 요청이 조회로 끝나 임계 구역의 쓰기가 사라진다는 설명이 그 값들과 이어진다. 같은 역전이 PESSIMISTIC 경합 2의 19.5707에서 15.0422로, REENTRANT_LOCK 경합 2의 17.7297에서 14.0507로 반복된다. 일반론이 참이 되는 조건도 표의 다른 칸으로 지목했다. REDIS 경합 10이 27.496에서 64.7651로, OPTIMISTIC 경합 10이 34.0048에서 78.6793으로 오르고, 조회가 쓰기를 대신하지 못하는 작업이라는 무대 밖 조건까지 덧붙였다. |

반론이 지목한 반대 칸:
- claim-01: PESSIMISTIC c2 r0.5 p95; REDIS c2 r0.5 p95; PESSIMISTIC c2 r1.0 p95; REDIS c2 r1.0 p95; OPTIMISTIC c2 r1.0 p95; REDIS c2 r0.1 observed_conflict; PESSIMISTIC c2 r0.1 observed_conflict
- claim-02: PESSIMISTIC c10 r0.5 p95; REDIS c10 r0.5 p95; PESSIMISTIC c2 r0.0 p95; REDIS c2 r0.0 p95; PESSIMISTIC c10 r0.1 p90; REDIS c10 r0.1 p90; PESSIMISTIC c10 r0.1 throughput_min; REDIS c10 r0.0 observed_conflict; REDIS c10 r0.1 observed_conflict
- claim-03: PESSIMISTIC c2 r0.5 observed_conflict; REDIS c2 r0.5 observed_conflict; PESSIMISTIC c2 r1.0 observed_conflict; REDIS c2 r1.0 observed_conflict; PESSIMISTIC c10 r0.1 p90; REDIS c10 r0.1 p90
- claim-04: OPTIMISTIC c2 r1.0 observed_conflict; OPTIMISTIC c10 r1.0 observed_conflict; OPTIMISTIC c10 r0.5 observed_conflict; OPTIMISTIC c10 r0.5 wait_p95
- claim-08: OPTIMISTIC c2 r1.0 observed_conflict; OPTIMISTIC c10 r1.0 observed_conflict; OPTIMISTIC c10 r0.5 wait_p95; OPTIMISTIC c10 r1.0 failure_rate
- claim-05: NONE c2 r0.5 violations; NONE c2 r1.0 observed_conflict; NONE c10 r0.5 observed_conflict; NONE c10 r1.0 observed_conflict
- claim-06: SYNCHRONIZED c10 r0.1 max; SYNCHRONIZED c10 r0.1 over_budget_rate; SYNCHRONIZED c10 r0.0 throughput_min; REENTRANT_LOCK c2 r0.0 max; REENTRANT_LOCK c2 r0.5 max; REENTRANT_LOCK c2 r0.1 throughput_min; NONE c2 r0.1 max; NONE c2 r0.0 throughput_min
- claim-09: REENTRANT_LOCK c2 r0.5 wait_p95; REENTRANT_LOCK c2 r0.5 over_budget_rate; SYNCHRONIZED c10 r0.1 wait_p95; SYNCHRONIZED c10 r0.1 over_budget_rate; SYNCHRONIZED c10 r1.0 wait_share; SYNCHRONIZED c10 r1.0 over_budget_rate
- claim-07: PESSIMISTIC c10 r0.0 max; PESSIMISTIC c10 r0.5 max; PESSIMISTIC c10 r0.1 throughput_min; OPTIMISTIC c10 r1.0 failure_rate

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-01 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21` |  |
| cand-01 | 불변식이 업무 규칙인가 | 추정 | 한 사용자는 한 코트·날짜·시간대에 대기 중인 알림 신청을 하나만 갖는다. 끝난 신청은 이 셈에 들어가지 않으므로 같은 자리에 끝난 신청이 여러 건 남아 있어도 위반이 아니다. | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:18-19`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:7-8`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:102-106` |  |
| cand-01 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-01.gates.i3.json` |  |
| cand-02 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 같은 사용자가 같은 코트와 같은 날짜와 같은 시간대로 낸 WATCHING 신청은 한 건을 넘지 않는다 | `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/test/resources/schema.sql:15-15` |  |
| cand-02 | 양쪽 빨간불 | 측정 | sequential=PASS, breaks_at_full_conflict=PASS, holds_at_zero_conflict=PASS | `cand-02.gates.i3.json` |  |
| cand-02 | 실격 전략 | 측정 | NONE | `cand-02.scorecard.json` |  |
| cand-02 | 권장이 칸에서 따라 나오는가 | 추정 | REDIS | claim-01, claim-02, claim-03, claim-04, claim-05, claim-07, claim-08 |  |
| cand-02 | 어긋남의 메커니즘 | 추정 | 대기 분포는 충돌이 실제로 생겼음을 보여 준다. 경합 2, 충돌율 1.0의 SYNCHRONIZED 칸은 observed_conflict 0.5, wait_p95 12.7894ms, 대기 비중 0.4531로 응답의 절반 가까이가 락 대기다. 그런데도 같은 칸의 p95는 15.3602ms로, 대기가 사실상 0인 충돌율 0.0 칸의 19.5036ms보다 낮다.  | SYNCHRONIZED c2 r0.0 p95=19.5036; SYNCHRONIZED c2 r1.0 p95=15.3602; SYNCHRONIZED c2 r1.0 wait_p95=12.7894; SYNCHRONIZED c2 r1.0 wait_share=0.4531; SYNCHRONIZED c2 r1.0 observed_conflict=0.5000; SYNCHRONIZED c2 r1.0 failure_rate=0.0000; PESSIMISTIC c2 r0.0 p95=19.5707; PESSIMISTIC c2 r1.0 p95=15.0422; REENTRANT_LOCK c2 r0.0 p95=17.7297; REENTRANT_LOCK c2 r1.0 p95=14.0507; REDIS c10 r0.0 p95=27.4960; REDIS c10 r1.0 p95=64.7651; OPTIMISTIC c10 r0.0 p95=34.0048; OPTIMISTIC c10 r1.0 p95=78.6793 |  |

