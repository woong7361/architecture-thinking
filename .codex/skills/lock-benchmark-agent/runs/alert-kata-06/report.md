# 락 벤치마크 리포트 — run `alert-kata-06`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\alert-kata-06\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개. 후보 2개가 들어가고 11개가 상한에 잘렸다.
- 픽스처 상태: READY 2
- 스코어카드 1개, 빈 칸 0개
- 상한에 걸린 자리: cand-01 INTERPRETATION_FAILED (refine_cap)
- 이 run 에서 탈락시킨 규칙: ['compile']
- 탈락시킨 적 없는 규칙 (공허 후보): 27개. 여러 run 을 모아 다시 본다.
- 환경: db=MySQL, db_version=mysql:8.4.8, isolation=TRANSACTION_REPEATABLE_READ, pool_size=40, redis_image=redis:7.4-alpine

## 후보

### cand-01 — `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `AlertDispatchService.dispatch`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `AlertDispatchService.dispatch` 15-21행
- 종류: existing_lock, 일치 2, 세션 [1, 3]
- 자원: Redis 키 "lock:alert:court{courtId}:{playDate}:{timeSlot}" 와 "lock:availability:court{courtId}:{playDate}" 두 개를 함께 보유하는 구간
- 왜 깨지는가: 같은 코트·날짜의 두 락을 함께 잡는 구간이라 다른 경로가 반대 순서로 같은 두 키를 잡으면 서로 상대의 락을 기다리며 둘 다 진행하지 못한다.
- 왜 깨지는가: 신청락과 빈자리락을 둘 다 잡고 작업하므로, 다른 경로가 같은 두 키를 반대 순서로 잡으면 서로 상대의 키를 기다리며 예산이 끝날 때까지 맞물린다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-20`

```
LockRequest alert = LockRequest.alert(subscription);
        LockRequest availability =
                LockRequest.availability(subscription.courtId(), subscription.playDate());

        return facade.inOrder(List.of(alert, availability), session -> steps.afterBothLocked());
```

#### 픽스처

- 상태: **READY** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트·같은 날짜·같은 시간대에 대해 가질 수 있는 활성 상태 WATCHING 신청은 최대 하나다.
- 확인 방법: alert_subscriptions 에서 status 가 WATCHING 인 행을 user_id, court_id, play_date, time_slot 으로 묶어 묶음마다 하나를 넘은 행 수를 더한다. SELECT COALESCE(SUM(copies - 1), 0) FROM (SELECT COUNT(*) AS copies ... GROUP BY ... HAVING COUNT(*) > 1) 의 값이 위반 건수이고 0 이면 지켜진 것이다.
- 락 키: user_id, court_id, play_date, time_slot. alert_subscriptions 에서 활성 신청 하나를 지목하는 열 전부이고, 픽스처가 대상의 AlertLockKey 와 무관하게 이 넷을 이어 만든다.. keyIndex 가 바꾸는 열: user_id. 코트와 날짜와 시간대는 후보가 가리킨 한 구간에 고정하고 사용자만 keyIndex 로 바꾼다. 대상의 두 기존 전략이 모두 kata_users 행을 사용자별로 잠그므로 이 열이 바뀌면 자원도 전략의 잠금 단위도 함께 달라진다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertService.java:14-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:18-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:56-58`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 구간이 보유하는 두 Redis 락 자체는 invoke 가 잡지 않는다. 그 락을 그대로 두면 전략이 없을 때도 불변식이 지켜져 다섯 전략이 모두 같은 보호를 받고, 락이 없는 PESSIMISTIC 과 OPTIMISTIC 은 Redis 왕복이 얹히지 않아 서로 다른 작업을 한 시간을 비교하게 된다. 그래서 픽스처는 구간이 가리는 업무만 대고 락은 전략이 댄다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-14`: 같은 읽고-없으면-쓰기를 감싸는 트랜잭션 경계이지만 invoke 는 이 경로를 부르지 않는다. PESSIMISTIC 변형으로 선언한 자리이고, 그 전략을 재는 회차에서만 지난다. 바로 아래 줄의 lockUserForUpdate 가 이 경계 안에서 사용자 행을 잠근다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34`: 사용자 행에 PESSIMISTIC_WRITE 를 걸는 자리다. invoke 는 어떤 행도 잠그지 않으므로 이 줄을 지나지 않고, PESSIMISTIC 변형이 PessimisticAlertService.subscribe 를 통해서만 지난다. 이 잠금이 그 전략의 측정 대상이므로 invoke 에 넣으면 전략 없는 회차도 보호를 받는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:38-38`: 사용자 행의 version 열을 읽는 자리다. 낙관적 방식의 선행 읽기이고 invoke 는 version 을 보지 않으므로 이 줄을 지나지 않는다. OPTIMISTIC 변형이 VersionGuardedSubscribe.subscribe 를 통해 지난다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-15`: 대상의 낙관적 한 번의 시도가 쓰는 REQUIRES_NEW 트랜잭션 경계다. 이 타입과 메서드가 공개가 아니어서 기본 프록시 설정에서는 밖에서 부를 때 이 경계가 적용되지 않으므로 invoke 도 변형도 이 자리를 지나지 않고, 같은 전파 설정을 공개 메서드로 다시 쓴 VersionGuardedSubscribe 가 OPTIMISTIC 의 자리를 맡는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-23`: 버전을 조건부로 올린 뒤 같은 읽고-없으면-쓰기를 하는 대상의 낙관적 본문이다. invoke 는 버전을 건드리지 않으므로 밖이고, 공개가 아닌 메서드라 변형이 직접 부를 수 없어 같은 호출 순서를 그대로 옮긴 형제 구현이 OPTIMISTIC 을 수행한다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 충돌 예외를 받아 상한과 예산까지 다시 부르는 재시도 루프다. 재시도 횟수와 충돌 셈과 대기 시간은 하네스가 전략마다 같은 방식으로 재는 몫이라 변형은 한 번의 시도만 대고 이 루프는 쓰지 않는다. invoke 도 재시도하지 않으므로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 신청락을 잡고 같은 읽고-없으면-쓰기를 부르는 또 하나의 경로다. 이 경로가 신청락이 AlertService.subscribe 를 가린다는 사실의 근거이지만, 락을 품고 있어 invoke 경로에 넣지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:21-26`: 같은 두 락을 반대 순서로 잡는 갱신 경로다. 벤치마크는 한 경로의 임계 구역만 되풀이 호출하므로 반대 순서를 함께 돌리는 이 경로는 측정 대상 밖이다.

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | **하네스가 더한 구현** | `VersionGuardedSubscribe.subscribe` | invoke 와 같은 findActive 와 save 를 부르고 사용자 행의 version 열만 조건부로 올리며, 대상의 한 번의 시도인 OptimisticSubscriptionAttempt.subscribe 는 공개 메서드가 아니어서 기본 프록시 설정에서 트랜잭션 경계가 적용되지 않으므로 같은 호출 순서를 공개 메서드로 다시 썼다. |
| PESSIMISTIC | 대상에 있던 코드 | `PessimisticAlertService.subscribe` | — |

하네스가 더한 구현의 숫자는 대상의 코드에서 나온 것이 아니다. 얹힌 내용은 `cand-01.laid.i3.diff` 에 있고 사람이 대조할 자리다.

| 게이트 | 결과 | 상세 |
| --- | --- | --- |
| sequential | PASS | 10 keys invoked in sequence |
| breaks_at_full_conflict | PASS | 270 violations in 30 rounds |
| holds_at_zero_conflict | PASS | no violation in 30 rounds |
| variant | PASS | OPTIMISTIC: 20/20건 성공, 위반 0 |
| variant | PASS | PESSIMISTIC: 20/20건 성공, 위반 0 |

정제 이력:
- iteration 1 fixture_gen UNMEASURED: compile×1
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine PASS: 위반 없음

| 축 | 칸 | 근거 |
| --- | --- | --- |
| invariant_meaning | 3 | 불변식은 "한 사용자가 같은 코트·날짜·시간대에 가질 수 있는 활성 WATCHING 신청은 최대 하나"다. 운영자 입장에서 같은 사용자에게 같은 시간대 알림 신청이 둘 생긴 상태는 중복 발송으로 이어지므로 장애로 보고할 상태이고, 행 수 같은 구현 세부가 아니다. 규칙을 적은 좌표가 evidence에 있다: AlertService.java:16-18 의 `repository.findActive(command).orElseGet(() -> repository.save(...))` 가 있으면 재사용하고 없을 때만 만드는 읽고-없으면-쓰기이고, AlertRepository.java:18-21 의 `where a.userId = :userId and a.courtId = :courtId and a.playDate = :playDate and a.timeSlot = :timeSlot and a.status = :status` 가 그 하나를 지목하는 열과 활성 조건을 그대로 적는다. check() 의 DUPLICATE_COUNT 가 `WHERE status = 'WATCHING' GROUP BY user_id, court_id, play_date, time_slot HAVING COUNT(*) > 1` 로 묶어 규칙과 같은 범위를 세므로 더 넓지도 좁지도 않다. 다음 칸의 조건에서 멈췄다: 규칙이 허용하는 예외가 없다. AlertSubscription.java:35 가 status 를 WATCHING 으로만 쓰고 대상 어디에도 status 를 다른 값으로 바꾸는 자리가 없어, 불변식 조건에 반영할 예외도 그 좌표도 존재하지 않는다. |
| boundary | 4 | ACCESS_SITES_JSON 의 좌표 네 개를 하나씩 확인했다. AlertService.java:14 의 `@Transactional` 과 AlertRepository.java:57 의 `entityManager.persist(subscription)` 은 invoke 경로 안이다. invoke 가 `alertService.subscribe(request)` 를 부르고 그 본문이 findActive 와 save 를 부르므로 두 좌표를 지나며, SPEC 의 evidence 가 AlertService 14-18 과 AlertRepository 56-58 로 같은 자리를 댄다. AlertRepository.java:34 의 `entityManager.find(KataUser.class, userId, LockModeType.PESSIMISTIC_WRITE)` 와 AlertRepository.java:38 의 `SELECT version FROM kata_users WHERE id = ?` 는 out_of_scope 에 같은 좌표로 적혀 있고, 각각 PESSIMISTIC 변형이 PessimisticAlertService.subscribe 로만 지나는 행 잠금이라는 이유와 OPTIMISTIC 변형이 VersionGuardedSubscribe.subscribe 로만 지나는 선행 읽기라는 이유가 붙어 있다. invoke 본문에 잠금도 version 읽기도 없는 것이 코드에서 확인되므로 두 이유가 코드와 어긋나지 않는다. 어느 쪽도 아닌 좌표는 0개다. |
| key_scope | 4 | 명세의 lock_key 는 user_id, court_id, play_date, time_slot 네 열이고, 픽스처의 key(request) 가 `request.userId() + "|" + request.courtId() + "|" + request.playDate() + "|" + request.timeSlot()` 로 같은 넷을 이어 만든다. 불변식의 식별 열은 check() 의 `GROUP BY user_id, court_id, play_date, time_slot` 과 AlertRepository.java:19-20 의 where 절이 쓰는 같은 넷이므로, 키가 식별 열을 전부 포함하고 그보다 넓지도 않다. 범위가 같아 넓음에 대한 설명이 필요한 경우가 아니다. 다음 칸도 충족한다: 명세의 key_index_changes 가 "user_id. 코트와 날짜와 시간대는 후보가 가리킨 한 구간에 고정하고 사용자만 keyIndex 로 바꾼다" 고 적고, request(keyIndex, seq) 가 `new SubscribeCommand(FIRST_USER_ID + keyIndex, COURT_ID, PLAY_DATE, TIME_SLOT)` 로 user_id 만 keyIndex 로 움직이고 나머지 셋을 상수로 고정하는 것이 코드에서 확인된다. keyIndex 가 바꾸는 그 열이 키의 식별 열 안에 있어 keyIndex 가 다르면 키 문자열도 갈린다. |

#### 스코어카드

- 커버리지: 기대 48칸, 측정 48칸, 빈 칸 0개, 통과
- 실격 (불변식 위반): NONE

##### 경합 2, 충돌율 0.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.832 | 14.548 | 22.039 | — | 184.992 | 0.3% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| OPTIMISTIC | 10.724 | 14.711 | 21.231 | — | 39.713 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| PESSIMISTIC | 10.058 | 14.380 | 21.725 | — | 221.072 | 0.2% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REDIS | 10.901 | 15.189 | 20.129 | — | 27.728 | 0.0% | — | 6.6% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 9.950 | 14.195 | 21.409 | — | 35.388 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| SYNCHRONIZED | 9.729 | 14.114 | 21.071 | — | 46.749 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █▁       n=600
OPTIMISTIC         █▁       n=600
PESSIMISTIC        █▁       n=600
REDIS              █        n=600
REENTRANT_LOCK     █▁       n=600
SYNCHRONIZED       █▁       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REDIS → SYNCHRONIZED → OPTIMISTIC (앞과 동률. p50 차이가 산포 안) → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 0.1

설계 충돌율은 0.0이다. 요청 2건의 0.1는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.593 | 14.413 | 22.037 | — | 114.767 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| OPTIMISTIC | 10.623 | 13.995 | 20.750 | — | 27.351 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| PESSIMISTIC | 9.440 | 14.176 | 20.307 | — | 29.327 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REDIS | 10.335 | 14.705 | 19.744 | — | 25.795 | 0.0% | — | 5.1% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 9.275 | 14.119 | 20.836 | — | 45.836 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| SYNCHRONIZED | 9.085 | 14.255 | 20.646 | — | 43.999 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █▁       n=600
OPTIMISTIC         █▁       n=600
PESSIMISTIC        █        n=600
REDIS              █        n=600
REENTRANT_LOCK     █▁       n=600
SYNCHRONIZED       █▁       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REDIS → PESSIMISTIC → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 0.5

설계 충돌율은 0.0이다. 요청 2건의 0.5는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.830 | 14.500 | 26.194 | — | 84.100 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| OPTIMISTIC | 10.594 | 14.054 | 20.526 | — | 26.476 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 10.437 | 14.187 | 20.544 | — | 28.853 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REDIS | 10.460 | 14.575 | 20.089 | — | 25.924 | 0.0% | — | 4.9% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 9.201 | 13.463 | 19.251 | — | 26.397 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 9.512 | 13.889 | 21.641 | — | 41.600 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █▁       n=600
OPTIMISTIC         █▁       n=600
PESSIMISTIC        █▁       n=600
REDIS              █        n=600
REENTRANT_LOCK     █        n=600
SYNCHRONIZED       █▁       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → REDIS → OPTIMISTIC → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 경합 2, 충돌율 1.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.701 | 13.979 | 21.142 | — | 38.083 | 0.0% | — | — | 100.0% | 0.0% | 0.0% | 300 | 표본 부족 p99 |
| OPTIMISTIC | 10.277 | 20.230 | 27.188 | — | 44.143 | 0.0% | — | 35.3% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| PESSIMISTIC | 9.413 | 12.432 | 16.332 | — | 29.295 | 0.0% | — | — | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REDIS | 9.235 | 13.726 | 26.369 | — | 37.544 | 0.0% | — | 55.9% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 8.707 | 11.971 | 15.534 | — | 19.336 | 0.0% | — | 45.4% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 9.038 | 13.105 | 19.482 | — | 43.412 | 0.0% | — | 45.3% | 100.0% | 50.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               █▁       n=600
OPTIMISTIC         ██       n=600
PESSIMISTIC        █        n=600
REDIS              █▂       n=600
REENTRANT_LOCK    ▂█        n=600
SYNCHRONIZED      ▁█        n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 12.296 | 21.722 | 30.227 | — | 32.370 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95 |
| OPTIMISTIC | 13.649 | 21.088 | 24.672 | — | 25.352 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 12.281 | 22.425 | 26.844 | — | 29.063 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| REDIS | 14.476 | 23.210 | 28.504 | — | 33.917 | 0.0% | — | 4.7% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 13.425 | 23.155 | 29.594 | — | 36.354 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95 |
| SYNCHRONIZED | 12.508 | 22.793 | 28.225 | — | 34.296 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▃█       n=600
OPTIMISTIC         ▃█       n=600
PESSIMISTIC        ▃█       n=600
REDIS              ▂█       n=600
REENTRANT_LOCK     ▂█       n=600
SYNCHRONIZED       ▃█       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): OPTIMISTIC → PESSIMISTIC → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → REDIS (앞과 동률. p50 차이가 산포 안) → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.1

설계 충돌율은 0.0이다. 요청 10건의 0.1는 키를 함께 쓰는 요청이 둘 미만이라 충돌할 상대가 없다. 이 조건은 충돌율 0.0과 같은 조건으로 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 11.973 | 21.682 | 32.133 | — | 34.111 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| OPTIMISTIC | 14.108 | 22.599 | 32.767 | — | 36.136 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |
| PESSIMISTIC | 12.999 | 22.312 | 27.855 | — | 29.976 | 0.0% | — | — | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REDIS | 14.144 | 22.149 | 26.126 | — | 29.811 | 0.0% | — | 4.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 11.922 | 21.558 | 25.506 | — | 26.503 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 11.863 | 22.066 | 41.317 | — | 45.601 | 0.0% | — | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▄█       n=600
OPTIMISTIC         ▁█       n=600
PESSIMISTIC        ▂█       n=600
REDIS              ▁█       n=600
REENTRANT_LOCK     ▄█       n=600
SYNCHRONIZED       ▃█       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → REDIS (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 0.5

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 11.229 | 21.607 | 27.398 | — | 30.615 | 0.0% | — | — | 50.0% | 0.0% | 0.0% | 240 | 표본 부족 p99 |
| OPTIMISTIC | 13.529 | 24.237 | 65.178 | — | 75.789 | 0.0% | — | 46.3% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p50 |
| PESSIMISTIC | 12.290 | 20.000 | 25.516 | — | 27.963 | 0.0% | — | — | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p50/max |
| REDIS | 12.459 | 22.028 | 59.146 | — | 67.362 | 0.0% | — | 58.0% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| REENTRANT_LOCK | 11.975 | 20.192 | 26.854 | — | 34.592 | 0.0% | — | 39.1% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 max |
| SYNCHRONIZED | 11.011 | 19.159 | 27.053 | — | 36.807 | 0.0% | — | 38.2% | 50.0% | 40.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▄█       n=600
OPTIMISTIC         ▃█▃      n=600
PESSIMISTIC        █▇       n=600
REDIS              ▄█▁      n=600
REENTRANT_LOCK     ██       n=600
SYNCHRONIZED       █▅       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED → REDIS → OPTIMISTIC (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 경합 10, 충돌율 1.0

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 10.715 | 20.998 | 27.630 | — | 29.564 | 0.0% | — | — | 100.0% | 0.0% | 0.0% | 540 | 표본 부족 p99, 산포 큼 p95 |
| OPTIMISTIC | 11.325 | 62.566 | 75.386 | — | 83.738 | 0.0% | — | 88.1% | 100.0% | 90.0% | 50.0% | 0 | 표본 부족 p99 |
| PESSIMISTIC | 10.339 | 18.204 | 25.007 | — | 32.305 | 0.0% | — | — | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99, 산포 큼 p95 |
| REDIS | 9.865 | 59.294 | 106.508 | — | 118.327 | 0.0% | — | 94.1% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |
| REENTRANT_LOCK | 9.142 | 19.520 | 27.973 | — | 33.117 | 0.0% | — | 85.9% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |
| SYNCHRONIZED | 9.153 | 21.212 | 31.587 | — | 37.941 | 0.0% | — | 85.8% | 100.0% | 90.0% | 0.0% | 0 | 표본 부족 p99 |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▄█       n=600
OPTIMISTIC         ▁▂█      n=600
PESSIMISTIC        █▄       n=600
REDIS              ▃▆█▂     n=600
REENTRANT_LOCK     ██       n=600
SYNCHRONIZED       ▆█       n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK → SYNCHRONIZED → OPTIMISTIC → REDIS → NONE (실격. 불변식 위반)

#### 해석

- 상태: **INTERPRETATION_FAILED** (iteration 3)
- claim-01: 전략 없음은 충돌이 설계된 칸에서 불변식을 깬다. 경합 2·충돌율 1.0에서 위반 300건, 경합 10·충돌율 0.5에서 240건, 경합 10·충돌율 1.0에서 540건이다.
  - NONE c2 r1.0 violations=300
  - NONE c10 r0.5 violations=240
  - NONE c10 r1.0 violations=540
- claim-02: 충돌율 0.1 열은 측정된 두 경합 모두에서 세 후보의 p95 순서가 REDIS·PESSIMISTIC·OPTIMISTIC으로 같다. 경합 2에서 19.7439ms와 20.3067ms와 20.7498ms로 1.0059ms 안에 들고, 경합 10에서 26.1263ms와 27.8554ms와 32.7673ms로 벌어지지만 순서는 그대로이며 셋 다 지연 예산 200ms의 6분의 1 아래다. 이 순서는 충돌율 축을 벗어나면 유지되지 않고, 0.0에서는 claim-03의 칸처럼 PESSIMISTIC이 최저가 아니며 0.5와 1.0에서는 claim-05와 claim-04의 칸처럼 PESSIMISTIC이 최저가 된다.
  - REDIS c2 r0.1 p95=19.7439
  - PESSIMISTIC c2 r0.1 p95=20.3067
  - OPTIMISTIC c2 r0.1 p95=20.7498
  - REDIS c10 r0.1 p95=26.1263
  - PESSIMISTIC c10 r0.1 p95=27.8554
  - OPTIMISTIC c10 r0.1 p95=32.7673
  - 표시: spread, environment
- claim-03: 충돌율 0.0 열에서는 측정된 두 경합 모두 PESSIMISTIC이 세 후보 중 최저가 아니다. 경합 2에서 REDIS 20.1294ms가 최저이고 OPTIMISTIC 21.2314ms와 PESSIMISTIC 21.7248ms가 뒤따라 셋의 간격이 1.5954ms이며, 경합 10에서는 OPTIMISTIC 24.6722ms가 최저이고 PESSIMISTIC 26.8443ms와 REDIS 28.5038ms가 뒤따라 간격이 3.8316ms다.
  - REDIS c2 r0.0 p95=20.1294
  - OPTIMISTIC c2 r0.0 p95=21.2314
  - PESSIMISTIC c2 r0.0 p95=21.7248
  - OPTIMISTIC c10 r0.0 p95=24.6722
  - PESSIMISTIC c10 r0.0 p95=26.8443
  - REDIS c10 r0.0 p95=28.5038
  - 표시: spread, environment
- claim-04: 충돌율 1.0 열에서는 측정된 두 경합 모두 PESSIMISTIC의 p95가 세 후보 중 가장 낮다. 경합 2에서 16.3323ms 대 REDIS 26.3694ms와 OPTIMISTIC 27.188ms이고, 경합 10에서 25.0072ms 대 REDIS 106.5077ms와 OPTIMISTIC 75.3863ms다.
  - PESSIMISTIC c2 r1.0 p95=16.3323
  - REDIS c2 r1.0 p95=26.3694
  - OPTIMISTIC c2 r1.0 p95=27.1880
  - PESSIMISTIC c10 r1.0 p95=25.0072
  - REDIS c10 r1.0 p95=106.5077
  - OPTIMISTIC c10 r1.0 p95=75.3863
  - 표시: spread, environment
- claim-05: 충돌율 0.5 열은 두 경합이 서로 다르게 나온다. 경합 10에서 PESSIMISTIC 25.5159ms가 REDIS 59.1464ms와 OPTIMISTIC 65.1778ms보다 낮지만, 경합 2에서는 REDIS 20.0889ms와 OPTIMISTIC 20.5256ms와 PESSIMISTIC 20.5445ms가 0.4556ms 안에 붙어 세 후보가 갈리지 않는다.
  - PESSIMISTIC c10 r0.5 p95=25.5159
  - REDIS c10 r0.5 p95=59.1464
  - OPTIMISTIC c10 r0.5 p95=65.1778
  - REDIS c2 r0.5 p95=20.0889
  - OPTIMISTIC c2 r0.5 p95=20.5256
  - PESSIMISTIC c2 r0.5 p95=20.5445
  - 표시: spread, environment
- claim-06: 충돌율 0.1로 설계한 칸에서 관측 충돌은 경합 2와 경합 10 모두 세 후보 전부 0.0이다.
  - REDIS c2 r0.1 observed_conflict=0.0000
  - PESSIMISTIC c2 r0.1 observed_conflict=0.0000
  - OPTIMISTIC c2 r0.1 observed_conflict=0.0000
  - REDIS c10 r0.1 observed_conflict=0.0000
  - PESSIMISTIC c10 r0.1 observed_conflict=0.0000
  - OPTIMISTIC c10 r0.1 observed_conflict=0.0000
- claim-07: REDIS의 p95는 경합 10에서 충돌율 0.1의 26.1263ms에서 충돌율 1.0의 106.5077ms로 늘고, 그 칸에서 대기가 지연의 0.9411을 차지한다.
  - REDIS c10 r0.1 p95=26.1263
  - REDIS c10 r1.0 p95=106.5077
  - REDIS c10 r1.0 wait_share=0.9411
  - 표시: environment
- claim-08: 경합 10·충돌율 1.0에서 OPTIMISTIC의 실패율은 0.5이고 같은 칸의 REDIS와 PESSIMISTIC은 0.0이며, 충돌율 0.5의 OPTIMISTIC도 0.0이다.
  - OPTIMISTIC c10 r1.0 failure_rate=0.5000
  - OPTIMISTIC c10 r0.5 failure_rate=0.0000
  - REDIS c10 r1.0 failure_rate=0.0000
  - PESSIMISTIC c10 r1.0 failure_rate=0.0000
- claim-09: 충돌이 실제로 난 칸에서 REENTRANT_LOCK의 p95가 REDIS보다 낮다. 경합 2·충돌율 1.0에서 15.5341ms 대 26.3694ms, 경합 10·충돌율 1.0에서 27.9725ms 대 106.5077ms이고, 충돌율 0.0으로 내려가면 경합 2에서 21.4091ms 대 20.1294ms, 경합 10에서 29.5936ms 대 28.5038ms로 순서가 뒤집힌다.
  - REENTRANT_LOCK c2 r1.0 p95=15.5341
  - REDIS c2 r1.0 p95=26.3694
  - REENTRANT_LOCK c10 r1.0 p95=27.9725
  - REDIS c10 r1.0 p95=106.5077
  - REENTRANT_LOCK c2 r0.0 p95=21.4091
  - REDIS c2 r0.0 p95=20.1294
  - REENTRANT_LOCK c10 r0.0 p95=29.5936
  - REDIS c10 r0.0 p95=28.5038
  - 표시: spread, single_jvm, environment
- claim-10: 지연 예산 200ms 초과율이 0이 아닌 칸은 둘이다. 경합 2·충돌율 0.0의 NONE이 0.0033, 같은 좌표의 PESSIMISTIC이 0.0017이고, 경합 2·충돌율 0.1의 세 후보는 모두 0.0이다.
  - NONE c2 r0.0 over_budget_rate=0.0033
  - PESSIMISTIC c2 r0.0 over_budget_rate=0.0017
  - REDIS c2 r0.1 over_budget_rate=0.0000
  - PESSIMISTIC c2 r0.1 over_budget_rate=0.0000
  - OPTIMISTIC c2 r0.1 over_budget_rate=0.0000
  - 표시: environment
- claim-11: PESSIMISTIC의 p95는 측정된 두 경합 행 모두에서 충돌율 1.0 칸이 그 행의 최저다. 경합 10은 26.8443ms와 27.8554ms와 25.5159ms와 25.0072ms이고 경합 2는 21.7248ms와 20.3067ms와 20.5445ms와 16.3323ms로, 각 행에서 충돌율이 한 칸 오를 때 한 번은 올라가지만 행의 최저는 충돌율이 가장 높은 칸에 있다. 지표를 꼬리 쪽 max로 옮기면 경합 10에서 이 방향이 뒤집힌다.
  - PESSIMISTIC c10 r0.0 p95=26.8443
  - PESSIMISTIC c10 r0.1 p95=27.8554
  - PESSIMISTIC c10 r0.5 p95=25.5159
  - PESSIMISTIC c10 r1.0 p95=25.0072
  - PESSIMISTIC c2 r0.0 p95=21.7248
  - PESSIMISTIC c2 r0.1 p95=20.3067
  - PESSIMISTIC c2 r0.5 p95=20.5445
  - PESSIMISTIC c2 r1.0 p95=16.3323
  - 표시: spread, environment
- claim-12: PESSIMISTIC의 max는 충돌율을 따라 두 경합 행이 서로 반대로 간다. 경합 10은 충돌율 0.0의 29.063ms에서 충돌율 1.0의 32.3054ms로 오르고, 경합 2는 221.0719ms에서 29.2949ms로 내린다.
  - PESSIMISTIC c10 r0.0 max=29.0630
  - PESSIMISTIC c10 r1.0 max=32.3054
  - PESSIMISTIC c2 r0.0 max=221.0719
  - PESSIMISTIC c2 r1.0 max=29.2949
  - 표시: spread, environment

**권장: PESSIMISTIC**
- 한정 조건: contention, conflict_rate, instances, environment
- 근거 주장: claim-02, claim-03, claim-04, claim-05, claim-06, claim-08, claim-10, claim-11
- 치르는 것: 프로파일 지점에 가장 가까운 경합 2·충돌율 0.1 칸에서 REDIS보다 p95가 0.5628ms 높고 충돌율 0.0 열에서는 두 경합 모두 최저 자리를 내주는 것을 받아들이는 선택이며, 경합은 측정된 2와 10 사이의 보간이라 프로파일의 3에서 직접 잰 값이 없고, 충돌율이 0.1 근처에 머문다는 조건이 깨져 0.5 이상으로 올라가면 근거는 claim-05와 claim-04 쪽으로 옮겨가고 0.0 쪽으로 내려가면 claim-03 쪽으로 옮겨가며, 인스턴스 둘 이상은 측정 축이 아니어서 DB 행 잠금이 인스턴스 바깥에서도 같은 자원을 가린다는 구조적 전제에 기대고, 값은 MySQL 8.4.8과 redis 7.4-alpine과 풀 40과 REPEATABLE READ 환경의 것이며, 이 전략만 wait_ms 가 비어 지연 가운데 잠금 대기 몫을 이 표에서 떼어 볼 수 없다.

**일반론과 어긋난 칸.** 일반론: 비관적 락은 잠그니 느리고 낙관적 락은 잠그지 않으니 빠르다.
- OPTIMISTIC c2 r1.0 p95=27.1880
- PESSIMISTIC c2 r1.0 p95=16.3323
- OPTIMISTIC c10 r0.5 p95=65.1778
- PESSIMISTIC c10 r0.5 p95=25.5159
- OPTIMISTIC c2 r1.0 wait_share=0.3527
- OPTIMISTIC c10 r1.0 failure_rate=0.5000
- 이 조건에서 왜 그런가: 관측 충돌이 0보다 큰 칸에서 순서가 뒤집힌다. 경합 2·충돌율 1.0에서 OPTIMISTIC의 p95 27.188ms는 PESSIMISTIC의 16.3323ms보다 높고, 경합 10·충돌율 0.5에서는 65.1778ms 대 25.5159ms로 벌어진다. 그 메커니즘을 보여 주는 값은 대기 분포와 실패 종류다. OPTIMISTIC은 행을 잠그지 않지만 경합 2·충돌율 1.0에서 대기가 지연의 0.3527을 차지하고, 경합 10·충돌율 1.0에서는 실패율 0.5가 남는다. 잠금 대신 다시 하는 비용이 대기로 나타나고 끝내 상한에서 떨어진다는 뜻이다. 같은 축에서 PESSIMISTIC의 p95는 claim-11처럼 행의 최저가 충돌율 1.0 칸에 있어 충돌이 늘어도 오르지 않는다.
- 일반론이 참이 되는 조건: 관측 충돌이 0.0인 칸에서는 둘이 붙거나 OPTIMISTIC이 앞선다. 경합 2·충돌율 0.1에서 OPTIMISTIC 20.7498ms와 PESSIMISTIC 20.3067ms의 차는 0.4431ms이고, 경합 10·충돌율 0.0에서는 OPTIMISTIC 24.6722ms가 PESSIMISTIC 26.8443ms보다 낮아 claim-03의 칸이 일반론 방향이다. 일반론이 폭을 갖고 참이 되려면 잠금 대기 비용이 재시도 비용보다 커지는 무대여야 하고, 이 표에서 관측 충돌이 0보다 큰 세 칸은 모두 반대 방향이다.

한계:
- 48개 칸 모두 단일 JVM 무대에서 쟀다. SYNCHRONIZED와 REENTRANT_LOCK의 값은 인스턴스가 둘 이상인 지점으로 옮길 수 없고, claim-09는 그래서 무대 안의 비교로만 읽힌다.
- 환경 종속이다. MySQL 8.4.8, redis 7.4-alpine, 풀 40, REPEATABLE READ인 이 하드웨어와 컨테이너의 값이므로 절대 밀리초를 다른 환경으로 옮길 수 없다.
- 불변식과 그 검사식은 추정이다. 활성 WATCHING 행이 사용자·코트·날짜·시간대마다 최대 하나라는 전제와 묶음별 초과 행 수를 세는 질의가 맞다는 가정 위에서만 위반 건수가 뜻을 갖는다.
- 48개 칸 전부에서 p99가 표본 부족으로 비어 있고 tail_ratio도 비어 있다. p95 위의 꼬리는 이 표가 말하지 못하며, claim-12의 max가 꼬리에 대해 남은 유일한 지표다.
- runs 가 2다. spread_exceeded 가 붙은 칸의 통계는 두 회차 사이 산포가 10%를 넘었다는 뜻이고, claim-02의 1.0059ms와 권장이 치르는 0.5628ms처럼 1ms 안쪽 차이는 이 산포와 구분되지 않는다.
- 격자는 경합 2와 10만 쟀다. 프로파일 지점인 경합 3은 측정된 칸이 아니고, 두 점 사이를 어떻게 지나는지는 비어 있다.
- 충돌율 0.1로 설계한 칸의 관측 충돌이 0.0이다. 프로파일 지점에 가장 가까운 칸이 잠금 경합을 실제로 겪지 않았으므로 그 칸의 전략 간 차이는 잠금 동작의 차이가 아니다.
- 세 후보의 p95 순위는 충돌율에 따라 바뀐다. 충돌율 0.0 열에서는 두 경합 모두 PESSIMISTIC이 최저가 아니고 0.5와 1.0 열에서는 최저이며, 프로파일의 0.1은 그 경계 바로 옆이라 권장은 충돌율이 낮게 유지된다는 조건과 함께만 선다.
- 충돌율 0.5 열에서 두 경합의 결론이 다르다. 경합 10에서는 PESSIMISTIC이 다른 두 후보와 30ms 이상 벌어지지만 경합 2에서는 세 후보가 0.4556ms 안에 붙어, 이 열의 전략 차이는 경합에 달려 있다.
- 인스턴스 수는 측정 축이 아니다. 스코어카드는 단일 인스턴스 가정에서 쟀고, 인스턴스 둘에서 추가로 드는 왕복이나 경합은 이 표에 없다.
- NONE과 PESSIMISTIC은 wait_ms 가 비어 있다. 이 두 전략의 지연 가운데 대기 몫은 다른 전략과 같은 방식으로 비교할 수 없다.

### cand-02 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `AlertService.subscribe`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertService.java` `AlertService.subscribe` 14-19행
- 종류: read_modify_write, 일치 2, 세션 [1, 3]
- 자원: alert_subscriptions 행 중 userId = command.userId() and courtId = command.courtId() and playDate = command.playDate() and timeSlot = command.timeSlot() and status = 'WATCHING'
- 왜 깨지는가: 같은 키로 두 요청이 동시에 들어오면 둘 다 findActive에서 빈 결과를 보고 각각 persist하여 같은 신청 행이 두 개 생긴다.
- 왜 깨지는가: 같은 신청 키로 두 요청이 동시에 들어오면 둘 다 findActive에서 빈 결과를 보고 각각 persist 해서 WATCHING 행이 중복으로 쌓인다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`

```
@Transactional
```

#### 픽스처

- 상태: **READY** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 한 코트의 한 날짜 한 시간대를 지켜보는 WATCHING 신청은 많아야 한 건이다
- 확인 방법: status = 'WATCHING' 행을 user_id, court_id, play_date, time_slot 으로 묶어 전체 행 수에서 서로 다른 묶음의 수를 뺀다. 묶음마다 한 건을 넘긴 행 수가 위반 건수가 된다
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/test/resources/schema.sql:15-15`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 같은 읽고-없으면-쓰기를 재시도로 감싼 바깥 루프다. 하네스가 VariantSpec.retrying 으로 재시도와 대기를 직접 돌리므로 이 루프를 부르면 재시도가 두 겹이 되어 버린 시도의 시간을 두 번 센다. OPTIMISTIC 변형은 이 루프 안쪽의 한 번의 시도를 부른다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34`: PESSIMISTIC 변형이 사용자 행에 쓰기 잠금을 거는 줄이고 invoke 는 이 줄을 부르지 않는다. 잠그는 행은 kata_users 이므로 불변식이 걸린 신청 행을 읽거나 쓰지 않는다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:38-38`: OPTIMISTIC 변형이 사용자 행의 버전을 읽는 줄이고 invoke 는 이 줄을 부르지 않는다. kata_users 의 version 열만 읽으므로 신청 행을 바꾸지 않는다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-15`: OPTIMISTIC 변형이 들어가는 트랜잭션 경계다. invoke 는 AlertService 의 경계를 쓰므로 이 줄을 지나지 않는다. 이 경계가 버전 비교 실패를 한 번의 시도로 끊어 주고 그 재시도는 하네스가 맡는다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-14`: PESSIMISTIC 변형이 들어가는 트랜잭션 경계다. invoke 는 AlertService 의 경계를 쓰므로 이 줄을 지나지 않는다. 경계 안에서 하는 일은 사용자 행 잠금 뒤의 같은 읽고-없으면-쓰기다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 읽고-없으면-쓰기를 Redis 스핀락으로 감싸 부른다. 분산락은 하네스의 REDIS 어댑터가 key() 로 잡으므로 이 경로를 invoke 에 두면 같은 구간을 두 번 잠근 시간을 재게 된다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 신청락과 가용성락을 순서대로 잡은 뒤 발송 단계를 부른다. 두 자원을 잠그고 임계 구역의 업무도 신청 생성이 아니므로 같은 구간이 아니다
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 신청 키로 LockRequest.alert 를 만들어 창구에 추가로 잠그기만 하고 신청 행을 읽거나 쓰지 않는다. 이 구간이 닿는 것은 같은 이름의 락 키이고 자원 자체가 아니므로 불변식을 깰 수 없다. 더해서 이 경로가 만드는 키의 userId 는 0 인데 request 는 1 이상만 내므로 격자의 어느 키와도 겹치지 않는다

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | 대상에 있던 코드 | `OptimisticSubscriptionAttempt.subscribe` | — |
| PESSIMISTIC | 대상에 있던 코드 | `PessimisticAlertService.subscribe` | — |

| 게이트 | 결과 | 상세 |
| --- | --- | --- |
| sequential | PASS | 10 keys invoked in sequence |
| breaks_at_full_conflict | PASS | 270 violations in 30 rounds |
| holds_at_zero_conflict | PASS | no violation in 30 rounds |
| variant | PASS | OPTIMISTIC: 20/20건 성공, 위반 0 |
| variant | PASS | PESSIMISTIC: 20/20건 성공, 위반 0 |

정제 이력:
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine PASS: 위반 없음

| 축 | 칸 | 근거 |
| --- | --- | --- |
| invariant_meaning | 3 | 불변식 "한 사용자가 한 코트의 한 날짜 한 시간대를 지켜보는 WATCHING 신청은 많아야 한 건"은 구현 세부가 아니라 운영자가 깨지면 장애로 보고할 상태다. 같은 키로 WATCHING 행이 둘이면 한 사용자에게 같은 시간대 알림이 중복 발송된다. 규칙을 적은 좌표가 evidence에 있다. AlertService.java:16-18 의 findActive().orElseGet(save) 는 활성 신청이 있으면 새로 만들지 않는다는 약속을 코드로 적고, AlertRepository.java:19-21 은 user_id·court_id·play_date·time_slot 과 status 로 그 활성 행을 식별한다. schema.sql:15 의 idx_active_lookup 도 같은 열 묶음을 가리킨다. 4 칸에서 멈춘 이유는 규칙이 허용하는 예외인 "끝난 신청은 새 신청을 막지 않는다"를 말하는 좌표가 evidence에 없다. invariant_check 는 status = 'WATCHING' 으로 그 예외를 조건에 반영했지만, 그것을 진술하는 자리는 AlertSubscriptionTest.java:126-133 의 endedSubscriptionDoesNotPreventANewSubscription 이고 evidence 는 이를 인용하지 않았다. 인용된 AlertRepository.java:19-21 의 and a.status = :status 는 파라미터로 받는 조회 조건이어서 비활성 행의 중복이 허용된다는 규칙 자체를 말하지는 않는다. |
| boundary | 4 | 넘겨받은 좌표 네 개를 하나씩 대조했다. AlertService.java:14 의 @Transactional 은 invoke 가 alertService.subscribe 를 부르므로 invoke 경로 안이다. AlertRepository.java:57 의 persist 는 같은 경로의 repository.save 가 지나는 줄이고 evidence 에도 있다. AlertRepository.java:34 의 find(PESSIMISTIC_WRITE) 와 AlertRepository.java:38 의 version 조회는 둘 다 out_of_scope 에 좌표와 이유가 적혀 있다. 전자는 잠그는 행이 kata_users 라 신청 행을 읽거나 쓰지 않는다는 이유, 후자는 kata_users.version 열만 읽는다는 이유다. 두 줄은 AlertRepository.java 를 열어 실제로 KataUser 와 kata_users 만 건드리는 것을 확인했다. 어느 쪽에도 속하지 않은 좌표는 없다. |
| key_scope | 4 | 명세의 lock_key 는 user_id, court_id, play_date, time_slot 이고 불변식의 식별 열도 같은 넷이다. 픽스처의 key() 는 request.userId() + "/" + courtId() + "/" + playDate() + "/" + timeSlot() 을 돌려주어 그 네 열로만 키를 만들므로 더 좁지도 넓지도 않다. check() 의 DUPLICATE_COUNT 도 GROUP BY user_id, court_id, play_date, time_slot 으로 같은 묶음을 센다. 4 칸 조건인 keyIndex 가 바꾸는 열도 맞다. 명세의 key_index_changes 가 user_id 라고 적었고, request(keyIndex, seq) 는 new SubscribeCommand(FIRST_USER_ID + keyIndex, COURT_ID, PLAY_DATE, TIME_SLOT) 로 사용자 열만 keyIndex 로 움직이고 나머지 셋은 상수로 고정한다. 그 열이 키의 식별 열에 들어 있어 keyIndex 가 다르면 락 키와 불변식 묶음이 함께 갈린다. |

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-01 | 후보 좌표 | 측정 | 일치 2/3 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21` |  |
| cand-01 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트·같은 날짜·같은 시간대에 대해 가질 수 있는 활성 상태 WATCHING 신청은 최대 하나다. | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertService.java:14-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:18-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:56-58` |  |
| cand-01 | 양쪽 빨간불 | 측정 | sequential=PASS, breaks_at_full_conflict=PASS, holds_at_zero_conflict=PASS, variant=PASS, variant=PASS | `cand-01.gates.i3.json` |  |
| cand-01 | OPTIMISTIC 변형이 invoke 와 같은 업무인가 | 추정 | invoke 와 같은 findActive 와 save 를 부르고 사용자 행의 version 열만 조건부로 올리며, 대상의 한 번의 시도인 OptimisticSubscriptionAttempt.subscribe 는 공개 메서드가 아니어서 기본 프록시 설정에서 트랜잭션 경계가 적용되지 않으므로 같은 호출 순서를 공개 메서드로 다시 썼다. | `cand-01.laid.i3.diff` |  |
| cand-01 | 실격 전략 | 측정 | NONE | `cand-01.scorecard.json` |  |
| cand-01 | 권장이 칸에서 따라 나오는가 | 추정 | PESSIMISTIC | claim-02, claim-03, claim-04, claim-05, claim-06, claim-08, claim-10, claim-11 |  |
| cand-01 | 어긋남의 메커니즘 | 추정 | 관측 충돌이 0보다 큰 칸에서 순서가 뒤집힌다. 경합 2·충돌율 1.0에서 OPTIMISTIC의 p95 27.188ms는 PESSIMISTIC의 16.3323ms보다 높고, 경합 10·충돌율 0.5에서는 65.1778ms 대 25.5159ms로 벌어진다. 그 메커니즘을 보여 주는 값은 대기 분포와 실패 종류다. OPTIMISTIC은 행을 잠그지 않지만 경합 | OPTIMISTIC c2 r1.0 p95=27.1880; PESSIMISTIC c2 r1.0 p95=16.3323; OPTIMISTIC c10 r0.5 p95=65.1778; PESSIMISTIC c10 r0.5 p95=25.5159; OPTIMISTIC c2 r1.0 wait_share=0.3527; OPTIMISTIC c10 r1.0 failure_rate=0.5000 |  |
| cand-02 | 후보 좌표 | 측정 | 일치 2/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 한 코트의 한 날짜 한 시간대를 지켜보는 WATCHING 신청은 많아야 한 건이다 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/test/resources/schema.sql:15-15` |  |
| cand-02 | 양쪽 빨간불 | 측정 | sequential=PASS, breaks_at_full_conflict=PASS, holds_at_zero_conflict=PASS, variant=PASS, variant=PASS | `cand-02.gates.i3.json` |  |

