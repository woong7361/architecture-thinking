# 락 벤치마크 리포트 — run `alert-kata-03`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\alert-kata-03\workspace`
- 발견 세션 3개. 후보 2개가 들어가고 6개가 상한에 잘렸다.
- 픽스처 상태: FIXTURE_FAILED 1, READY 1
- 스코어카드 1개, 빈 칸 16개
- 상한에 걸린 자리: cand-01 FIXTURE_FAILED (refine_cap), cand-02 FIXTURE_FAILED (refine_cap), cand-02 INTERPRETATION_FAILED (refine_cap)
- 이 run 에서 탈락시킨 규칙: ['compile', 'coordinate_absent']
- 탈락시킨 적 없는 규칙 (공허 후보): 17개. 여러 run 을 모아 다시 본다.
- 환경: pool_size=40, isolation=REPEATABLE_READ, db_version=8.4.8, db=mysql

## 후보

### cand-01 — `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch` 15-21행
- 종류: existing_lock, 일치 3, 세션 [1, 2, 3]
- 자원: Redis 키 두 개: subscription의 courtId·playDate·timeSlot으로 만든 신청락 키와 courtId·playDate로 만든 빈자리락 키
- 왜 깨지는가: 같은 코트·날짜를 다루는 다른 경로와 동시에 들어오면 두 키를 잡는 순서가 엇갈려 서로가 쥔 키를 기다리다 예산이 끝날 때까지 아무도 진행하지 못한다.
- 왜 깨지는가: 같은 코트와 날짜를 다루는 갱신 경로가 동시에 들어오면 두 키를 서로 다른 순서로 잡아 양쪽이 상대의 키를 기다린다.
- 왜 깨지는가: 이 경로는 신청락을 먼저 올린 집합을 넘기므로 빈자리락을 먼저 잡는 경로와 겹치면 서로 상대가 쥔 키를 기다린다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-20`

```
        LockRequest alert = LockRequest.alert(subscription);
        LockRequest availability =
                LockRequest.availability(subscription.courtId(), subscription.playDate());

        return facade.inOrder(List.of(alert, availability), session -> steps.afterBothLocked());
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자의 같은 코트·날짜·시간대에 대한 WATCHING 알림 신청은 한 건을 넘지 않는다.
- 확인 방법: alert_subscriptions 에서 status 가 WATCHING 인 행을 user_id, court_id, play_date, time_slot 으로 묶고, 두 건 이상인 묶음의 여분 행 수를 합한 값을 위반 건수로 돌려준다. 테이블에는 그 네 열에 대한 유일 제약이 없어 중복은 데이터베이스가 아니라 이 집계로만 드러난다. reset 이 회차 전에 테이블을 비우므로 센 행은 그 회차의 invoke 가 넣은 것뿐이고, 회차는 -Dtest 로 이 테스트 클래스만 돌리므로 같은 테이블에 직접 SQL 을 쓰는 기존 테스트는 회차에 들어오지 않는다.
- 락 키: user_id, court_id, play_date, time_slot. 불변식이 한 자리로 묶는 네 열 전부이고 그보다 넓지도 좁지도 않다. key() 가 이 네 값만으로 bench:dispatch: 로 시작하는 문자열을 만들고 전략 어댑터는 그 키로만 잠근다.. keyIndex 가 바꾸는 열: user_id, court_id, play_date, time_slot 네 열이며 lock_key 의 식별 열과 같다. request 는 user_id 를 FIRST_USER_ID + keyIndex, court_id 를 FIRST_COURT_ID + keyIndex, play_date 를 FIRST_PLAY_DATE 에서 keyIndex 일 뒤, time_slot 을 06:00 에서 시작하는 30분 격자의 keyIndex 번째 구간으로 만들어 네 열 모두 keyIndex 에 대해 일대일이다. 준비한 키 범위를 벗어난 keyIndex 는 request 가 거부한다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-20`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/test/resources/schema.sql:9-13`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:8-8`, `src/main/java/com/thinking/tennis/kata/RedisSpinLock.java:58-58`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:16-31`: 같은 행을 네 열과 status 로 읽는 조회다. 발송 경로는 작업 본문을 창구에 넘기는 자리로 받으므로 대상 코드에는 본문이 없고, 픽스처가 그 자리에 넣은 본문은 같은 네 열과 같은 status 로 읽지만 엔티티 매니저와 그 트랜잭션 경계를 지나지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:56-59`: 같은 행을 넣는 저장이다. 픽스처가 넣은 본문은 같은 다섯 열에 한 건을 넣지만 이 엔티티 매니저 경로를 거치지 않으므로 invoke 가 이 자리를 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19`: 같은 신청 행을 만들지만 창구를 거치지 않고 데이터 접근만으로 중복을 판단하므로 두 락 구간 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 신청 행을 신청락 한 개만 쥐고 다루는 경로다. 발송 경로의 두 락 집합을 창구에 넘기지 않아 invoke 가 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-20`: 같은 신청 행을 계정 행 잠금으로 가리는 경로다. 발송 경로의 두 락을 지나지 않아 invoke 가 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-24`: 같은 신청 행을 계정 버전 비교로 가리고 새 트랜잭션에서 넣는 자리다. 발송 경로의 두 락을 지나지 않아 invoke 가 부르지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 위 시도를 재시도로 감싸는 바깥 경로다. 행에 닿는 일은 감싼 시도가 하고 이 자리는 예산과 횟수만 다루므로 두 락 구간 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 같은 두 락 키를 반대 순서로 잡는 경로다. 픽스처의 invoke 는 발송 경로만 호출하므로 이 경로는 회차에 들어오지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertSubscription.java:30-36`: 행의 다섯 열을 채우는 매핑이고 실제 저장은 AlertRepository 가 한다. 픽스처의 본문은 같은 열에 직접 넣으므로 이 매핑을 지나지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:89-289`: 기존 테스트가 같은 테이블에 직접 SQL 을 쓰는 자리다. 준비와 회차마다 테이블을 비우고, 한 행의 status 를 ENDED 로 바꾸고, 네 열과 status 로 행을 세고 읽는다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertWorkDurationTest.java:107-151`: 기존 테스트가 같은 테이블을 직접 비우는 자리 세 곳이다. 준비와 순차 호출마다와 동시 회차마다 테이블을 비운다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/LockComparisonTest.java:71-166`: 기존 테스트가 같은 테이블을 직접 비우고 네 열과 status 로 세는 자리다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/RetryJitterComparisonTest.java:86-229`: 기존 테스트가 같은 테이블을 직접 비우고 네 열과 status 로 세는 자리다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/RetryWaitCurveTest.java:77-198`: 기존 테스트가 같은 테이블을 직접 비우고 네 열과 status 로 세는 자리다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlUnderrunTest.java:115-261`: 기존 테스트가 같은 테이블을 직접 비우고 네 열과 status 로 세는 자리다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlOverrunTest.java:113-271`: 기존 테스트가 같은 테이블을 직접 비우는 자리 두 곳이다. 준비와 좀비 락 준비에서 테이블을 비운다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/TtlFirstCallTest.java:91-102`: 기존 테스트가 같은 테이블을 직접 비우는 자리 두 곳이다. 첫 호출 전과 두 번째 호출 전에 테이블을 비운다. 벤치 회차는 -Dtest 로 벤치 테스트 클래스만 돌리므로 이 자리는 회차에 들어오지 않는다.

정제 이력:
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine FAIL: coordinate_absent×7
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine PASS: 위반 없음
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine PASS: 위반 없음

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

### cand-02 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe` 14-19행
- 종류: read_modify_write, 일치 3, 세션 [1, 2, 3]
- 자원: alert_subscriptions 행: userId = command.userId() AND courtId = command.courtId() AND playDate = command.playDate() AND timeSlot = command.timeSlot() AND status = 'WATCHING'
- 왜 깨지는가: 같은 키의 두 요청이 조회 시점에 둘 다 없음을 보고 각자 저장하면 같은 조건의 WATCHING 신청 행이 둘 생긴다.
- 왜 깨지는가: 두 요청이 같은 조건으로 동시에 조회하면 양쪽 다 행이 없다고 보고 각자 persist 하므로 같은 신청 행이 둘 생긴다.
- 왜 깨지는가: 같은 조건의 두 요청이 동시에 findActive에서 모두 빈 결과를 받으면 각자 persist를 수행해 같은 userId·courtId·playDate·timeSlot의 WATCHING 행이 두 건 생긴다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`

```
    @Transactional
```

#### 픽스처

- 상태: **READY** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 한 코트의 한 날짜 한 시간대에 가지는 WATCHING 상태의 알림 신청은 최대 한 건이다.
- 확인 방법: status = 'WATCHING' 인 행을 user_id, court_id, play_date, time_slot 으로 묶고, 건수가 1을 넘는 묶음마다 초과분을 더해 위반 건수로 센다. 회차 전에 테이블을 비우므로 세는 행은 그 회차의 invoke 가 넣은 것뿐이고, 합이 0이면 불변식이 지켜진 것이다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id, court_id, play_date, time_slot 네 식별 열을 모두 가른다. 열마다 keyIndex 에 대해 일대일인 값을 주므로 keyIndex 가 다르면 네 열이 모두 다르다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:56-59`, `src/test/resources/schema.sql:15-15`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 같은 네 열의 WATCHING 행을 만드는 재시도 고리다. 본문은 OptimisticSubscriptionAttempt.subscribe 를 다시 부르고 충돌 예외를 받아 다시 시도하는 일만 하며, 신청 행을 직접 읽거나 쓰지 않는다. 별도 빈이고 invoke 는 AlertService 프록시만 부르므로 이 자리는 지나지 않는다. 변형 호출이 돌려주어야 하는 측정 항목의 원문을 이 사본에서 읽을 수 없어 variant 도 비워 두었다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 같은 코트와 날짜와 시간대의 신청락을 창구에 추가로 요구하는 갱신 경로다. 잠긴 구간에서 하는 일은 호출자가 넘긴 단계 훅이고 신청 행을 읽거나 쓰지 않는다. 빈이 아니라 테스트가 창구와 훅을 직접 조립해 만드는 클래스이므로 invoke 가 지나지 않는다. 요구하는 신청락의 키도 AlertLockKey 라 사용자를 뺀 세 열이고 픽스처의 키보다 넓다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34`: 사용자 행에 비관적 쓰기 락을 거는 줄이다. 이 줄을 부르는 자리는 PessimisticAlertService 뿐이고 AlertService.subscribe 는 findActive 와 save 만 부르므로 invoke 가 이 줄을 지나지 않는다. 잠그는 대상도 kata_users 행이어서 불변식이 세는 신청 행을 읽거나 쓰지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:38-38`: 사용자 행의 판본을 읽는 줄이다. 이 줄을 부르는 자리는 OptimisticSubscriptionAttempt 뿐이고 AlertService.subscribe 는 부르지 않으므로 invoke 가 지나지 않는다. 읽는 대상도 kata_users 의 version 열이어서 신청 행을 건드리지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-20`: 같은 네 열의 WATCHING 행에 같은 조회-없으면-저장을 수행하지만 사용자 행을 먼저 잠그는 별도 빈이다. invoke 는 AlertService 프록시만 부르므로 이 자리는 지나지 않는다. 변형 호출이 돌려주어야 하는 측정 항목의 원문을 이 사본에서 읽을 수 없어 variant 도 비워 두었다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-24`: 같은 네 열의 WATCHING 행에 같은 조회-없으면-저장을 수행하지만 사용자 판본을 올려 충돌을 가리는 별도 빈이다. invoke 가 지나지 않고, 변형 호출의 반환 항목을 읽을 수 없어 variant 도 비워 두었다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: AlertService.subscribe 를 Redis 스핀락으로 감싸 같은 행을 만들지만 빈이 아니라 테스트가 직접 조립하는 클래스다. 잠그는 키도 사용자를 뺀 세 열이라 픽스처의 키보다 넓다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 발송 경로도 같은 네 열의 WATCHING 행을 읽고 쓰지만 본문을 호출자가 넘기는 자리로만 받고 두 락 창구를 거친다. AlertService 를 부르지 않으므로 invoke 경로 밖이다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:89-91`: 기존 통합 테스트가 같은 두 테이블을 직접 비우고 채운다. 벤치 테스트는 자기 컨테이너와 자기 스프링 컨텍스트를 쓰고 -Dbench=true 로만 켜지므로 그 자리와 같은 데이터를 공유하지 않는다.

| 게이트 | 결과 | 상세 |
| --- | --- | --- |
| sequential | PASS | 10 keys invoked in sequence |
| breaks_at_full_conflict | PASS | 270 violations in 30 rounds |
| holds_at_zero_conflict | PASS | no violation in 30 rounds |

정제 이력:
- iteration 1 fixture_gen UNMEASURED: compile×1
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine FAIL: coordinate_absent×8
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine PASS: 위반 없음
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine PASS: 위반 없음

| 축 | 칸 | 근거 |
| --- | --- | --- |
| invariant_meaning | 3 | 불변식은 "한 사용자가 한 코트의 한 날짜 한 시간대에 가지는 WATCHING 상태의 알림 신청은 최대 한 건"이고, 운영자 입장에서 이 상태가 깨지면 같은 자리에 중복 신청이 남아 같은 사용자에게 같은 알림이 두 번 나가므로 장애로 보고할 사안이다. 행 수 같은 구현 세부가 아니다. 범위도 같다. evidence의 AlertService.java 16-18 `repository.findActive(command).orElseGet(() -> repository.save(...))` 가 그 규칙을 코드로 말하고, 그 findActive 가 AlertRepository.java 16-30 에서 user_id, court_id, play_date, time_slot, status=WATCHING 으로 조회하므로 명세의 resource 조건과 같은 열, 같은 상태다. 더 넓거나 좁은 자원을 말하지 않는다. 다음 칸 조건에서 멈췄다: 규칙이 허용하는 예외는 종료된 신청이 있으면 같은 자리에 새 WATCHING 행을 다시 만드는 것이고(AlertSubscriptionTest.java 125-132: 종료 후 subscribe 가 새 id 를 돌려주고 테이블에는 2행, WATCHING 은 1행), 이 예외는 불변식이 status='WATCHING' 으로 범위를 좁힌 데에 반영돼 있으나 그 예외 좌표가 evidence 에 없다. evidence 의 네 좌표는 AlertService 14, AlertService 16-18, AlertRepository 56-59, schema.sql 15 뿐이고, 종료 상태를 말하는 테스트나 schema.sql 6 의 중복 판단 주석은 들어 있지 않다. |
| boundary | 4 | 넘겨받은 접근 지점은 네 개다. AlertService.java 14-14 `@Transactional` 과 AlertRepository.java 57-57 `entityManager.persist(subscription)` 는 invoke 경로 안이다. 픽스처의 invoke 는 `service.subscribe(request.command())` 이고 AlertService.java 14-19 의 트랜잭션 프록시를 지나 16-18 의 save 로 AlertRepository.java 56-59 를 부르므로 57 줄을 지난다. AlertRepository.java 34-34 `entityManager.find(KataUser.class, userId, LockModeType.PESSIMISTIC_WRITE)` 와 38-38 의 `SELECT version FROM kata_users` 는 out_of_scope 에 좌표와 이유가 있고, 읽은 코드와 맞는다. AlertService.subscribe 는 findActive 와 save 만 부르므로 두 줄을 지나지 않고, 두 줄이 건드리는 대상은 kata_users 라 불변식이 세는 alert_subscriptions 행이 아니다. invoke 경로에도 없고 out_of_scope 에도 없는 좌표는 없다. |
| key_scope | 4 | 명세의 lock_key 는 user_id, court_id, play_date, time_slot 이고 불변식이 한 자리로 묶는 식별 열도 같은 네 개다. 픽스처의 `key` 는 `"bench:subscribe:" + command.userId() + ":" + command.courtId() + ":" + command.playDate() + ":" + command.timeSlot()` 로 그 네 열만 쓰므로 넓지도 좁지도 않다. 코드 주석도 대상 코드의 AlertLockKey 가 사용자를 뺀 세 열이어서 쓰지 않았다고 적어 키를 넓히지 않은 것을 확인해 준다. 상위 칸 조건도 충족한다. key_index_changes 가 네 식별 열을 모두 가르고 열마다 keyIndex 에 대해 일대일이라고 적었고, `request` 코드가 `FIRST_USER_ID + keyIndex`, `FIRST_COURT_ID + keyIndex`, `FIRST_PLAY_DATE.plusDays(keyIndex)`, `timeSlot(keyIndex)` 로 네 열을 모두 바꾼다. timeSlot 은 `FIRST_SLOT_MINUTES + keyIndex * SLOT_MINUTES` 를 시작으로 하는 15분 구간이라 keyIndex 마다 다른 문자열이고, PREPARED_KEYS 가 64 여서 하루 범위를 넘지 않는다. 바꾸는 열 집합이 키의 식별 열 집합과 같다. |

#### 스코어카드

- 커버리지: 기대 48칸, 측정 32칸, 빈 칸 16개, 통과
- 실격 (불변식 위반): NONE
- 빈 칸 PESSIMISTIC c2 r0.0: fixture provides no variant for PESSIMISTIC
- 빈 칸 PESSIMISTIC c2 r0.1: fixture provides no variant for PESSIMISTIC
- 빈 칸 PESSIMISTIC c2 r0.5: fixture provides no variant for PESSIMISTIC
- 빈 칸 PESSIMISTIC c2 r1.0: fixture provides no variant for PESSIMISTIC
- 빈 칸 PESSIMISTIC c10 r0.0: fixture provides no variant for PESSIMISTIC
- 빈 칸 PESSIMISTIC c10 r0.1: fixture provides no variant for PESSIMISTIC
- 빈 칸 PESSIMISTIC c10 r0.5: fixture provides no variant for PESSIMISTIC
- 빈 칸 PESSIMISTIC c10 r1.0: fixture provides no variant for PESSIMISTIC
- 빈 칸 OPTIMISTIC c2 r0.0: fixture provides no variant for OPTIMISTIC
- 빈 칸 OPTIMISTIC c2 r0.1: fixture provides no variant for OPTIMISTIC
- 빈 칸 OPTIMISTIC c2 r0.5: fixture provides no variant for OPTIMISTIC
- 빈 칸 OPTIMISTIC c2 r1.0: fixture provides no variant for OPTIMISTIC
- 빈 칸 OPTIMISTIC c10 r0.0: fixture provides no variant for OPTIMISTIC
- 빈 칸 OPTIMISTIC c10 r0.1: fixture provides no variant for OPTIMISTIC
- 빈 칸 OPTIMISTIC c10 r0.5: fixture provides no variant for OPTIMISTIC
- 빈 칸 OPTIMISTIC c10 r1.0: fixture provides no variant for OPTIMISTIC

##### 경합 2, 충돌율 0.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 7.796 | 14.028 | 20.564 | — | 351.736 | 0.5% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REDIS | 11.135 | 15.105 | 22.053 | — | 32.401 | 0.0% | — | 5.9% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 9.151 | 13.413 | 18.679 | — | 115.071 | 0.2% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| SYNCHRONIZED | 9.124 | 13.211 | 17.947 | — | 25.499 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE              ▁█▁       n=600
REDIS              █▁       n=600
REENTRANT_LOCK     █        n=600
SYNCHRONIZED       █        n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REDIS → REENTRANT_LOCK → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 0.1

설계 충돌율은 0.0이다. 요청 2건의 0.1는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.222 | 13.807 | 18.936 | — | 29.671 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REDIS | 10.179 | 15.001 | 21.067 | — | 42.202 | 0.0% | — | 4.8% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 8.729 | 13.907 | 20.359 | — | 610.263 | 0.3% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| SYNCHRONIZED | 8.528 | 13.256 | 19.380 | — | 25.534 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █        n=600
REDIS              █▁       n=600
REENTRANT_LOCK     █▁       n=600
SYNCHRONIZED      ▁█        n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REDIS → REENTRANT_LOCK → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 0.5

설계 충돌율은 0.0이다. 요청 2건의 0.5는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.320 | 13.568 | 18.764 | — | 22.180 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 9.830 | 14.487 | 20.264 | — | 35.272 | 0.0% | — | 4.6% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 9.068 | 13.392 | 18.549 | — | 23.115 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 8.044 | 12.985 | 18.248 | — | 25.168 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █        n=600
REDIS              █▁       n=600
REENTRANT_LOCK     █        n=600
SYNCHRONIZED      ▁█        n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → REDIS → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 1.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.303 | 13.742 | 18.894 | — | 25.062 | 0.0% | — | — | 100.0% | 0.0% | 0.0% | 300 | 표본 부족 p99 |
| REDIS | 9.086 | 13.757 | 27.699 | — | 43.051 | 0.0% | — | 56.0% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 8.186 | 11.943 | 17.736 | — | 25.206 | 0.0% | — | 45.4% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| SYNCHRONIZED | 8.390 | 11.437 | 14.948 | — | 18.820 | 0.0% | — | 45.1% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █        n=600
REDIS             ▁█▃       n=600
REENTRANT_LOCK    ▁█        n=600
SYNCHRONIZED      ▂█        n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REENTRANT_LOCK → REDIS → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 12.507 | 22.939 | 29.002 | — | 30.595 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 13.229 | 21.963 | 27.281 | — | 28.304 | 0.0% | — | 4.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 11.408 | 21.055 | 31.138 | — | 32.652 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| SYNCHRONIZED | 12.402 | 22.042 | 27.246 | — | 28.986 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▂█       n=600
REDIS              ▃█       n=600
REENTRANT_LOCK     ▄█       n=600
SYNCHRONIZED       ▃█       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REDIS (앞과 동률. p50 차이가 산포 안) → REENTRANT_LOCK → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.1

설계 충돌율은 0.0이다. 요청 10건의 0.1는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 13.115 | 22.055 | 28.310 | — | 30.607 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 12.192 | 21.395 | 28.377 | — | 33.759 | 0.0% | — | 3.4% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 11.303 | 21.395 | 32.920 | — | 33.290 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| SYNCHRONIZED | 12.937 | 22.008 | 27.570 | — | 29.211 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▂█       n=600
REDIS              ▄█       n=600
REENTRANT_LOCK     ▄█       n=600
SYNCHRONIZED       ▃█       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REDIS (앞과 동률. p50 차이가 산포 안) → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.5

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 12.767 | 22.419 | 26.883 | — | 28.820 | 0.0% | — | — | 50.0% | 0.0% | 0.0% | 240 | 표본 부족 p99 |
| REDIS | 12.054 | 21.878 | 59.438 | — | 73.702 | 0.0% | — | 59.0% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 11.248 | 18.859 | 26.069 | — | 34.255 | 0.0% | — | 39.8% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| SYNCHRONIZED | 11.173 | 19.759 | 26.386 | — | 32.227 | 0.0% | — | 38.8% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▂█       n=600
REDIS              ▇█▂      n=600
REENTRANT_LOCK     █▄       n=600
SYNCHRONIZED       █▇       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → REDIS → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 1.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 13.003 | 22.804 | 30.454 | — | 35.681 | 0.0% | — | — | 100.0% | 0.0% | 0.0% | 540 | 표본 부족 p99, 산포 큼 max |
| REDIS | 9.337 | 58.683 | 107.436 | — | 118.575 | 0.0% | — | 94.0% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 8.810 | 19.358 | 29.942 | — | 38.434 | 0.0% | — | 85.9% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 8.803 | 18.890 | 27.262 | — | 31.180 | 0.0% | — | 86.0% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▁█       n=600
REDIS              ▃▅█▃     n=600
REENTRANT_LOCK    ▁██       n=600
SYNCHRONIZED      ▁█▇       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → REDIS → NONE (실격. 불변식 위반)

#### 해석

- 상태: **INTERPRETATION_FAILED** (iteration 3)
- claim-01: NONE에서 불변식 위반이 나타나기 시작하는 충돌율 경계는 경합에 따라 다르다. 경합 10에서는 충돌율 0.0과 0.1이 0건이고 0.5에서 240건, 1.0에서 540건으로 올라가는데, 경합 2에서는 0.0과 0.1과 0.5까지 0건이고 1.0에서만 300건이 된다. 경계가 갈리는 지점은 충돌율 0.5이며 같은 충돌율에서 경합 2는 0건, 경합 10은 240건이다.
  - NONE c10 r0.0 violations=0
  - NONE c10 r0.1 violations=0
  - NONE c10 r0.5 violations=240
  - NONE c10 r1.0 violations=540
  - NONE c2 r0.0 violations=0
  - NONE c2 r0.1 violations=0
  - NONE c2 r0.5 violations=0
  - NONE c2 r1.0 violations=300
- claim-02: 예산 200ms 초과는 측정된 격자에서 REENTRANT_LOCK 경합 2의 낮은 충돌율 두 칸에만 나타난다. 충돌율 0.0의 초과율은 0.0017, 0.1은 0.0033인데 같은 경합 2의 충돌율 0.5와 1.0에서는 0.0으로 돌아가고, 같은 낮은 충돌율의 REDIS 경합 2 두 칸도 0.0이다. 경합을 10으로 올리면 REENTRANT_LOCK의 충돌율 0.0과 0.1도 0.0이 되므로, 초과가 사라지는 경계는 충돌율 0.5와 경합 10 두 방향 모두다.
  - REENTRANT_LOCK c2 r0.0 over_budget_rate=0.0017
  - REENTRANT_LOCK c2 r0.1 over_budget_rate=0.0033
  - REENTRANT_LOCK c2 r0.5 over_budget_rate=0.0000
  - REENTRANT_LOCK c2 r1.0 over_budget_rate=0.0000
  - REDIS c2 r0.0 over_budget_rate=0.0000
  - REDIS c2 r0.1 over_budget_rate=0.0000
  - REENTRANT_LOCK c10 r0.0 over_budget_rate=0.0000
  - REENTRANT_LOCK c10 r0.1 over_budget_rate=0.0000
  - 표시: spread
- claim-03: 경합 10의 낮은 충돌율 구간에서 p95 순위는 SYNCHRONIZED가 가장 작고 REDIS가 다음이며 REENTRANT_LOCK이 가장 크다. 충돌율 0.1에서 27.5699ms, 28.3771ms, 32.9204ms이고 충돌율 0.0에서 27.2458ms, 27.2808ms, 31.1383ms인데, 경합 2 충돌율 0.1로 내려가면 REDIS 21.0675ms와 REENTRANT_LOCK 20.3593ms로 뒤 두 전략의 순위가 뒤바뀐다.
  - SYNCHRONIZED c10 r0.1 p95=27.5699
  - REDIS c10 r0.1 p95=28.3771
  - REENTRANT_LOCK c10 r0.1 p95=32.9204
  - SYNCHRONIZED c10 r0.0 p95=27.2458
  - REDIS c10 r0.0 p95=27.2808
  - REENTRANT_LOCK c10 r0.0 p95=31.1383
  - REDIS c2 r0.1 p95=21.0675
  - REENTRANT_LOCK c2 r0.1 p95=20.3593
  - 표시: spread
- claim-04: 경합 10에서 REDIS의 p95가 두 JVM 락보다 큰 것은 충돌율 0.5와 1.0 두 칸에서 함께 성립한다. 충돌율 1.0에서 REDIS 107.4363ms, SYNCHRONIZED 27.2625ms, REENTRANT_LOCK 29.9418ms이고 충돌율 0.5에서 REDIS 59.4381ms, SYNCHRONIZED 26.386ms, REENTRANT_LOCK 26.0692ms다. 충돌율 0.1로 내려가면 REDIS 28.3771ms가 REENTRANT_LOCK 32.9204ms보다 작아져 순위가 뒤집히므로 이 결론은 충돌율 0.5 이상에서만 선다.
  - REDIS c10 r1.0 p95=107.4363
  - SYNCHRONIZED c10 r1.0 p95=27.2625
  - REENTRANT_LOCK c10 r1.0 p95=29.9418
  - REDIS c10 r0.5 p95=59.4381
  - SYNCHRONIZED c10 r0.5 p95=26.3860
  - REENTRANT_LOCK c10 r0.5 p95=26.0692
  - REDIS c10 r0.1 p95=28.3771
  - REENTRANT_LOCK c10 r0.1 p95=32.9204
  - 표시: spread
- claim-05: REDIS의 지연 가운데 대기가 차지하는 지분은 경합 10 충돌율 0.1에서 0.034이고 충돌율 1.0에서 0.9404이며, 그 칸의 대기 p95는 103.8983ms다.
  - REDIS c10 r0.1 wait_share=0.0340
  - REDIS c10 r1.0 wait_share=0.9404
  - REDIS c10 r1.0 wait_p95=103.8983
- claim-06: REDIS의 예산 초과율은 경합 10의 충돌율 0.1과 0.5와 1.0에서 모두 0.0이고 경합 2 충돌율 0.1에서도 0.0이다. 여유가 좁아지는 방향은 경합 10에서 충돌율이 오르는 쪽이어서 p95가 충돌율 0.1의 28.3771ms에서 0.5의 59.4381ms, 1.0의 107.4363ms로 오르고 그 칸의 최대는 118.5749ms다. 초과율이 0.0에서 벗어나려면 충돌율 1.0을 넘거나 경합 10을 넘어야 하는데 두 조건 모두 격자 밖이므로 이 결론은 격자 안에서만 선다.
  - REDIS c10 r0.1 over_budget_rate=0.0000
  - REDIS c10 r0.5 over_budget_rate=0.0000
  - REDIS c10 r1.0 over_budget_rate=0.0000
  - REDIS c2 r0.1 over_budget_rate=0.0000
  - REDIS c10 r0.1 p95=28.3771
  - REDIS c10 r0.5 p95=59.4381
  - REDIS c10 r1.0 p95=107.4363
  - REDIS c10 r1.0 max=118.5749
- claim-07: 충돌이 관측되지 않는 구간에서 REDIS의 대기는 JVM 락보다 세 자리 크다. 경합 10 충돌율 0.1의 대기 p95는 REDIS 1.1142ms, SYNCHRONIZED 0.0012ms, REENTRANT_LOCK 0.0006ms이고 이웃 칸인 충돌율 0.0에서도 1.8118ms, 0.0011ms, 0.0004ms로 같은 방향이다. 충돌이 관측되는 칸으로 가면 JVM 락도 대기를 치러 충돌율 1.0에서는 REDIS 103.8983ms와 SYNCHRONIZED 25.3108ms로 배율이 한 자리로 줄어들므로, 세 자리 차이는 경합 10에서 충돌이 관측되지 않는 충돌율 0.1 이하 구간의 성질이다.
  - REDIS c10 r0.1 wait_p95=1.1142
  - SYNCHRONIZED c10 r0.1 wait_p95=0.0012
  - REENTRANT_LOCK c10 r0.1 wait_p95=0.0006
  - REDIS c10 r0.0 wait_p95=1.8118
  - SYNCHRONIZED c10 r0.0 wait_p95=0.0011
  - REENTRANT_LOCK c10 r0.0 wait_p95=0.0004
  - REDIS c10 r1.0 wait_p95=103.8983
  - SYNCHRONIZED c10 r1.0 wait_p95=25.3108

**권장: REDIS**
- 한정 조건: contention, conflict_rate, instances, environment
- 근거 주장: claim-01, claim-02, claim-04, claim-06, claim-07
- 치르는 것: 경합 3과 충돌율 0.1과 인스턴스 2와 MySQL 8.4.8·REPEATABLE_READ·커넥션 풀 40의 단일 JVM이라는 네 한정 아래에서, REDIS는 충돌이 관측되지 않는 칸에서도 경합 10 충돌율 0.1의 대기 p95 1.1142ms에 해당하는 프로세스 밖 왕복을 고정으로 치르고 경합 2 충돌율 0.1에서는 p95 21.0675ms로 REENTRANT_LOCK의 20.3593ms보다 느리며 충돌율 0.5 이상으로 올라가면 경합 10에서 p95 59.4381ms와 107.4363ms로 SYNCHRONIZED의 26.386ms와 27.2625ms보다 크게 벌어지는 것을 내준다.

**일반론과 어긋난 칸.** 일반론: 같은 키의 충돌율이 올라가면 락을 쓰는 전략의 지연은 커진다.
- SYNCHRONIZED c2 r0.0 p50=13.2115
- SYNCHRONIZED c2 r0.0 p95=17.9474
- SYNCHRONIZED c2 r1.0 p50=11.4367
- SYNCHRONIZED c2 r1.0 p95=14.9479
- SYNCHRONIZED c2 r1.0 wait_p50=0.0098
- SYNCHRONIZED c2 r1.0 wait_p95=12.4633
- SYNCHRONIZED c2 r1.0 wait_share=0.4507
- SYNCHRONIZED c2 r1.0 observed_conflict=0.5000
- 이 조건에서 왜 그런가: 경합 2에서 충돌율이 1.0이 되면 관측된 충돌은 0.5라서 두 요청 중 한 건만 기다리고, 그 대기는 꼬리에만 몰린다. 대기 p50은 0.0098ms인데 대기 p95는 12.4633ms이고 대기 지분은 0.4507이다. 중앙값 요청은 대기를 거의 치르지 않는 쪽이고 기다리지 않는 동안 같은 키 작업이 겹치지 않으므로, p50은 13.2115ms에서 11.4367ms로 내려가고 p95도 17.9474ms에서 14.9479ms로 내려간다. 직렬화가 더한 대기가 꼬리 한 쪽에만 들어가고 남은 쪽의 서비스 구간을 줄인 결과다.
- 일반론이 참이 되는 조건: 락 획득이 프로세스 밖 왕복을 거치거나 경합이 커져 대기가 중앙값까지 올라오면 일반론이 참이 된다. REDIS 경합 10에서 p95는 충돌율 0.1의 28.3771ms에서 0.5의 59.4381ms, 1.0의 107.4363ms로 오르고 1.0 칸의 대기 지분은 0.9404다. 같은 경합 10에서 SYNCHRONIZED도 충돌율 1.0에서 대기 p50이 17.2675ms로 올라 대기 지분 0.8602가 되고, p50은 충돌율 0.0의 22.0419ms에서 18.8899ms로 내려가 어긋남이 작아지되 남는다.

한계:
- 표의 모든 칸은 단일 JVM 한 대에서 측정했다. 인스턴스가 둘 이상일 때 SYNCHRONIZED와 REENTRANT_LOCK이 불변식을 지키지 못하는 사실은 이 표에서 나오지 않고, REDIS가 여러 인스턴스 사이에서 치르는 락 경쟁도 측정되지 않았다. 프로필이 인스턴스 2를 전제하므로 하나를 고른 근거의 결정적인 부분이 표 밖에 있다.
- 하나를 고른 결과는 격자의 다른 구역에서 순위가 바뀐다. 경합 2 충돌율 0.1에서 p95는 REENTRANT_LOCK 20.3593ms가 REDIS 21.0675ms보다 작고, 경합 10 충돌율 0.5와 1.0에서는 SYNCHRONIZED 26.386ms와 27.2625ms가 REDIS 59.4381ms와 107.4363ms보다 작다. 지연만 보면 JVM 락이 앞서는 구역이 있고, REDIS를 고른 이유는 그 구역의 지연이 아니라 인스턴스 축이다.
- 지연의 절대값은 이 하드웨어와 컨테이너, MySQL 8.4.8, REPEATABLE_READ, 커넥션 풀 40의 값이다. 다른 환경으로 절대값을 옮길 수 없고 전략 사이의 순서만 이 조건에서 읽을 수 있다.
- 불변식은 SPEC_JSON이 적은 판정 규칙에 따른 추정이다. 회차마다 테이블을 비우고 WATCHING 행을 네 열로 묶어 초과분을 세는 방식이며, 그 규칙이 실제 업무 규칙과 같은지는 표가 말하지 않는다.
- PESSIMISTIC과 OPTIMISTIC은 16칸이 모두 비어 있다. 픽스처가 두 전략의 변형을 제공하지 않아 어떤 좌표에서도 비교 대상이 아니고, 권장에서 빠진 것은 측정값이 나빠서가 아니라 값이 없어서다.
- 측정된 32칸 전부에서 p99와 tail_ratio가 표본 부족으로 비어 있다. 순위를 예산 초과율과 p95, p50까지만 말할 수 있고 그보다 먼 꼬리는 비교할 수 없다.
- 프로필 지점인 경합 3과 인스턴스 2는 격자에 없다. 경합은 2와 10 사이의 보간이고 인스턴스 축은 측정되지 않았다. 경합 30은 격자 밖이라 최악 가정 구간의 순위는 이 표에서 읽을 수 없다.
- 회차는 2회라 산포 추정의 표본이 둘이다. 여러 칸의 max가 산포 문턱 10%를 넘었고 REENTRANT_LOCK 경합 2 충돌율 0.1과 1.0, 경합 10 충돌율 0.0 및 0.1에서는 p95의 산포도 문턱을 넘었다. 순위가 뒤집히는 지점으로 지목한 경합 10 충돌율 0.1의 REENTRANT_LOCK p95가 그 칸에 들어간다.
- 예산 초과가 나타나는 조건은 격자 안에서 지목할 수 없다. REDIS는 측정된 여덟 칸 모두 초과율 0.0이고, 초과가 나타나려면 충돌율 1.0을 넘거나 경합 10을 넘어야 하는데 두 축 모두 격자가 끝나는 지점이다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-01 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21` |  |
| cand-01 | 불변식이 업무 규칙인가 | 추정 | 한 사용자의 같은 코트·날짜·시간대에 대한 WATCHING 알림 신청은 한 건을 넘지 않는다. | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-20`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/test/resources/schema.sql:9-13`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:8-8`, `src/main/java/com/thinking/tennis/kata/RedisSpinLock.java:58-58` |  |
| cand-01 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-01.gates.i3.json` |  |
| cand-02 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 한 코트의 한 날짜 한 시간대에 가지는 WATCHING 상태의 알림 신청은 최대 한 건이다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:56-59`, `src/test/resources/schema.sql:15-15` |  |
| cand-02 | 양쪽 빨간불 | 측정 | sequential=PASS, breaks_at_full_conflict=PASS, holds_at_zero_conflict=PASS | `cand-02.gates.i3.json` |  |
| cand-02 | 실격 전략 | 측정 | NONE | `cand-02.scorecard.json` |  |
| cand-02 | 권장이 칸에서 따라 나오는가 | 추정 | REDIS | claim-01, claim-02, claim-04, claim-06, claim-07 |  |
| cand-02 | 어긋남의 메커니즘 | 추정 | 경합 2에서 충돌율이 1.0이 되면 관측된 충돌은 0.5라서 두 요청 중 한 건만 기다리고, 그 대기는 꼬리에만 몰린다. 대기 p50은 0.0098ms인데 대기 p95는 12.4633ms이고 대기 지분은 0.4507이다. 중앙값 요청은 대기를 거의 치르지 않는 쪽이고 기다리지 않는 동안 같은 키 작업이 겹치지 않으므로, p50은 13.2115ms에서 11. | SYNCHRONIZED c2 r0.0 p50=13.2115; SYNCHRONIZED c2 r0.0 p95=17.9474; SYNCHRONIZED c2 r1.0 p50=11.4367; SYNCHRONIZED c2 r1.0 p95=14.9479; SYNCHRONIZED c2 r1.0 wait_p50=0.0098; SYNCHRONIZED c2 r1.0 wait_p95=12.4633; SYNCHRONIZED c2 r1.0 wait_share=0.4507; SYNCHRONIZED c2 r1.0 observed_conflict=0.5000 |  |

