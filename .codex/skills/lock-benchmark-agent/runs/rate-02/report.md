# 락 벤치마크 리포트 — run `rate-02`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\rate-02\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개가 서로 다른 자리 6개를 냈다.
- 압축: 자리 6개 가운데 묶음 1개, 폐기 2개, 채점 탈락 0개. 측정까지 간 후보 1개, 상한에 밀린 후보 0개.
- 픽스처 상태: READY 1
- 스코어카드 1개, 빈 칸 0개
- 상한에 걸린 자리: ? COMPRESSION_FAILED (gate), cand-02 INTERPRETATION_FAILED (refine_cap)
- 중단: SystemExit — 압축이 게이트를 지나지 못했다. 원장을 보라.
- 이 run 에서 탈락시킨 규칙: ['compile', 'coordinate_absent', 'spread_unflagged']
- 탈락시킨 적 없는 규칙 (공허 후보): 36개. 여러 run 을 모아 다시 본다.
- 환경: db=MySQL, db_version=8.4.8, isolation=REPEATABLE-READ, pool_size=300, mysql_image=mysql:8.4.8, redis_image=redis:7.4-alpine, java=25.0.5.1, cpus=20

## 압축

발견한 자리를 그 자리가 지키는 불변식으로 묶었다. 데이터 불변식이 없는 자리는 이 측정으로 다룰 수 없어 버렸다.

### 폐기한 자리

| 후보 | 근거 위치 | 이유 |
| --- | --- | --- |
| cand-01 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15` | 두 락을 정해진 순서로 요구하다 반대 순서 경로와 맞물려 서로를 기다리는 자리다. 깨지는 것은 데이터 조건이 아니라 진행이며, 잠긴 구간이 하는 일도 데이터 변경이 아니라 순서 기록 훅이므로 요청이 끝난 뒤 참이어야 할 데이터 조건을 적을 수 없다. |
| cand-03 | `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16` | 이미 쥔 락 위에 다른 락을 작업 도중 추가해 상대 경로와 서로의 보유 락을 기다리는 자리다. 위험이 진행 중단과 획득 예산 소진으로 나타나고 잠긴 구간이 변경하는 데이터가 없어, 요청이 끝난 뒤 확인할 데이터 조건이 없다. |

## 후보

### cand-02 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe`

#### 발견

- 위치: `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe` 14-19행
- 종류: read_modify_write, 일치 3, 세션 [1, 2, 3]
- 자원: alert_subscriptions 테이블에서 userId·courtId·playDate·timeSlot이 모두 같고 status='WATCHING'인 행
- 왜 깨지는가: 두 요청이 같은 조건의 활성 신청을 동시에 조회하면 둘 다 없음을 보고 각각 저장하므로 같은 조건의 WATCHING 행이 두 개 생긴다.
- 왜 깨지는가: 같은 키 조합의 두 요청이 동시에 findActive에서 모두 빈 결과를 받으면 둘 다 persist를 수행해 같은 조건의 WATCHING 신청이 두 건 남는다.
- 왜 깨지는가: 두 요청이 같은 조합을 동시에 조회하면 둘 다 빈 결과를 받아 각각 저장하므로 WATCHING 신청 행이 중복으로 삽입된다.
- 확정된 불변식: 한 사용자는 같은 코트의 같은 날짜 같은 시간대에 대해 활성 상태인 빈자리 알림 신청을 한 건만 가진다. 같은 조건의 활성 신청이 두 건 이상 남아 있으면 위반이다.
- 식별 열: user_id, court_id, play_date, time_slot / 락 키: user_id, court_id, play_date, time_slot
- 같은 불변식을 지키는 자리: cand-02, cand-04, cand-05, cand-06
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`

```
return repository.findActive(command)
```

#### 픽스처

- 상태: **READY** (iteration 1)
- 불변식 (추정. 사람이 대조할 것): 한 사용자는 같은 코트의 같은 날짜 같은 시간대에 대해 활성 상태인 빈자리 알림 신청을 한 건만 가진다. 같은 조건의 활성 신청이 두 건 이상 남아 있으면 위반이다.
- 확인 방법: status='WATCHING' 인 행을 user_id, court_id, play_date, time_slot 으로 묶고 COUNT(*) > 1 인 묶음의 수를 센다. 그 수가 위반 건수이며 0이면 지켜진 것이다. detail 에는 가장 많이 중복된 묶음의 user_id 와 그 묶음의 행 수를 적는다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id. court_id 와 play_date 와 time_slot 은 상수로 고정하므로 keyIndex 가 다르면 네 열로 이루어진 락 키도 다르고, 다른 kata_users 행과 다른 신청 행을 건드린다. user_id 는 불변식의 식별 열 가운데 하나다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:18-18`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 신청 행을 만드는 AlertService.subscribe 를 Redis 락으로 감싸 부르는 별도 경로다. 픽스처의 invoke 는 AlertService 를 직접 부르고 Redis 전략은 하네스 어댑터가 픽스처의 키로 잠그므로, 이 경로와 이 경로가 쓰는 AlertLockKey 는 측정에 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 대상이 낙관적 충돌을 다시 시도하는 루프다. 변형은 한 번의 시도인 OptimisticSubscriptionAttempt.subscribe 를 가리키고 재시도 루프와 충돌 셈은 라이브러리가 돌리므로, 이 루프의 코드와 이 클래스가 들고 있는 지표는 측정 경로 밖이다.

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | 대상에 있던 코드 | `OptimisticSubscriptionAttempt.subscribe` | — |
| PESSIMISTIC | 대상에 있던 코드 | `PessimisticAlertService.subscribe` | — |

| 게이트 | 결과 | 상세 |
| --- | --- | --- |
| sequential | PASS | 64 of 20000 places invoked in sequence, first and last included |
| breaks_under_crowding | PASS | 1 violations with 30 requests on one place |
| holds_when_spread | PASS | no violation with one request per place |
| variant | PASS | OPTIMISTIC: 5/30건 성공, 위반 0 |
| variant | PASS | PESSIMISTIC: 30/30건 성공, 위반 0 |

정제 이력:
- iteration 1 fixture_gen UNMEASURED: compile×1
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 1 fixture_gen PASS: 위반 없음

| 축 | 칸 | 근거 |
| --- | --- | --- |
| boundary | 4 | ACCESS_SITES_JSON 의 여섯 위치가 모두 설명된다. AlertService.java:14 의 @Transactional 과 AlertRepository.java:57 의 persist 는 invoke 가 부르는 alertService.subscribe 경로 안이고(AlertService.java:16-17 이 findActive 와 save 를 부른다), PessimisticAlertService.java:14 와 AlertRepository.java:34 는 variant_sources.PESSIMISTIC 이 가리키는 PessimisticAlertService.subscribe 경로이며 그 잠금 자리가 acquisitions 의 AlertRepository.java 33-35 로 올라와 있다. OptimisticSubscriptionAttempt.java:15 의 REQUIRES_NEW 와 AlertRepository.java:38 의 createNativeQuery 는 variant_sources.OPTIMISTIC 이 가리키는 OptimisticSubscriptionAttempt.subscribe 경로이고 그 안의 currentUserVersion 호출이 OptimisticSubscriptionAttempt.java:17 에 있다. 어느 쪽도 아닌 위치가 없다. |
| key_scope | 4 | lock_key 가 "user_id, court_id, play_date, time_slot" 이고 불변식이 쓰는 식별 열도 같은 네 열이다. 픽스처의 key 는 new SubscriptionKey(request.userId(), request.courtId(), request.playDate(), request.timeSlot()) 로 그 네 열을 그대로 쓰므로 키가 식별 열을 빠뜨리지도 넓지도 않다. request 는 new SubscribeCommand(FIRST_USER_ID + keyIndex, COURT_ID, PLAY_DATE, TIME_SLOT) 이어서 keyIndex 가 바꾸는 열은 user_id 하나이고 나머지 세 열은 상수다. key_index_changes 가 "user_id. court_id 와 play_date 와 time_slot 은 상수로 고정하므로"라고 적은 것과 코드가 일치한다. |
| section_shape | 4 | held_work 의 신고가 코드와 맞는다. 어댑터 경로는 AlertService.java:14 의 트랜잭션 하나 안에서 findActive 와 persist 와 커밋이 돌고, PESSIMISTIC 은 PessimisticAlertService.java:16 의 lockUserForUpdate 부터 같은 트랜잭션 커밋까지, OPTIMISTIC 은 AlertRepository.java:45-52 의 조건부 UPDATE 부터 커밋까지다. 변형이 얻는 잠금이 둘인데 acquisitions 에 사용자 행 잠금(33-35), 조건부 UPDATE 의 쓰기 잠금(44-54), 공통 삽입 자리(56-59)가 순서와 함께 모두 올라와 있다. beyond_invariant 가 커넥션 획득과 kata_users 행 잠금과 version UPDATE 를 불변식에 필요하지 않은 작업으로 갈라 두었고, 불변식 질의가 alert_subscriptions 만 묶는 것과 맞는다. 같은 두 잠금을 거꾸로 얻는 경로는 코드에 없다. 삽입 자리가 부모 행의 공유 잠금을 함께 쥔다는 사실은 acquisitions 의 세 번째 항목에 적혀 있고, AlertDispatchService.java:20 과 AvailabilityRefreshService.java:21-23 의 서로 다른 순서는 OrderedLockFacade 의 메모리 락이라 이 자리의 행 잠금과 다른 대상이다. |
| equivalence | 4 | PESSIMISTIC 의 extra_work 가 "kata_users 행을 PESSIMISTIC_WRITE 로 먼저 잠그는 왕복 하나"라고 적었고, PessimisticAlertService.java:16 의 lockUserForUpdate 가 AlertRepository.java:34 에서 entityManager.find(..., LockModeType.PESSIMISTIC_WRITE) 를 부른다. 그 뒤 17-19 줄은 AlertService.java:16-18 과 같아 "조회와 저장은 invoke 와 같다"도 맞는다. OPTIMISTIC 의 "SELECT 하나와 UPDATE 하나"는 OptimisticSubscriptionAttempt.java:17-18 의 currentUserVersion 과 advanceUserVersion 두 왕복에 대응하고, 충돌 시 처음부터 다시 돈다는 서술은 픽스처가 VariantSpec.retrying 으로 attempt 를 다시 부르는 것과 맞는다. 늘어나는 왕복 수가 숫자로 드러나며, extra_work_metric 이 PESSIMISTIC 은 "지연 분포 전체"와 Innodb_row_lock_waits, OPTIMISTIC 은 "지연 분포와 요청당 재시도 횟수"로 섞이는 지표를 지목했다. |

#### 스코어카드

- 커버리지: 기대 72칸, 측정 72칸, 빈 칸 0개, 통과
- 실격 (불변식 위반): NONE

##### 초당 10건이 들어오고 한 자리에 1건씩 몰린다

요청마다 다른 자리를 노려 서로 기다릴 일이 없다. 쓰이는 자리는 200개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 6.400 | 8.892 | 14.698 | ≈39.8 | 38.599 | 0.0% | 10 | 예 | — | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |
| OPTIMISTIC | 9.645 | 13.267 | 18.170 | ≈38.9 | 30.992 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |
| PESSIMISTIC | 9.445 | 12.138 | 25.898 | ≈50.0 | 41.508 | 0.0% | 10 | 예 | — | 0.0% | — | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |
| REDIS | 10.063 | 12.682 | 19.255 | ≈38.9 | 29.301 | 0.0% | 10 | 예 | 9.6% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |
| REENTRANT_LOCK | 8.460 | 11.094 | 14.545 | ≈25.1 | 22.765 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |
| SYNCHRONIZED | 9.471 | 11.347 | 15.630 | ≈32.8 | 30.012 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |

![초당 10건이 들어오고 한 자리에 1건씩 몰릴 때의 지연 분포](chart-10-1.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

근사 기호가 붙은 백분위는 이 그림의 분포에서 되읽은 값이다. 표의 다른 백분위는 실행마다 따로 구한 뒤 실행 사이 중앙값을 적은 값이므로, 되읽은 값이 최대 칸보다 클 수 있다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE              █▂        n=600
OPTIMISTIC         █        n=600
PESSIMISTIC       ▂█▁       n=600
REDIS              █        n=600
REENTRANT_LOCK    ▃█        n=600
SYNCHRONIZED      ▁█        n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → REDIS (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 초당 10건이 들어오고 한 자리에 2건씩 몰린다

2건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 2건은 200ms 안에 들어온다. 쓰이는 자리는 100개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 2.866 | 6.470 | 10.837 | ≈20.0 | 23.744 | 0.0% | 10 | 예 | — | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |
| OPTIMISTIC | 5.886 | 9.692 | 14.774 | ≈32.8 | 28.827 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |
| PESSIMISTIC | 2.640 | 6.153 | 12.111 | ≈19.2 | 17.881 | 0.0% | 10 | 예 | — | 0.0% | — | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |
| REDIS | 3.461 | 7.157 | 11.028 | ≈19.1 | 21.336 | 0.0% | 10 | 예 | 14.7% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |
| REENTRANT_LOCK | 2.109 | 5.723 | 9.173 | ≈19.2 | 18.250 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |
| SYNCHRONIZED | 2.269 | 9.350 | 13.465 | ≈19.9 | 24.134 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p50/p95/max |

![초당 10건이 들어오고 한 자리에 2건씩 몰릴 때의 지연 분포](chart-10-2.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

근사 기호가 붙은 백분위는 이 그림의 분포에서 되읽은 값이다. 표의 다른 백분위는 실행마다 따로 구한 뒤 실행 사이 중앙값을 적은 값이므로, 되읽은 값이 최대 칸보다 클 수 있다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE             ▇█▁        n=600
OPTIMISTIC        █▇        n=600
PESSIMISTIC      ██▂        n=600
REDIS            ▅█▂        n=600
REENTRANT_LOCK   ██▁        n=600
SYNCHRONIZED     █▂▇        n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → REDIS → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED → OPTIMISTIC (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 초당 10건이 들어오고 한 자리에 10건씩 몰린다

10건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 10건은 1000ms 안에 들어온다. 쓰이는 자리는 20개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 2.653 | 3.666 | 8.402 | ≈17.0 | 20.920 | 0.0% | 10 | 예 | — | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값 |
| OPTIMISTIC | 5.600 | 7.840 | 11.504 | ≈19.4 | 21.699 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 max |
| PESSIMISTIC | 2.748 | 3.862 | 8.298 | ≈16.1 | 18.785 | 0.0% | 10 | 예 | — | 0.0% | — | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값 |
| REDIS | 3.446 | 4.516 | 9.666 | ≈17.4 | 23.317 | 0.0% | 10 | 예 | 19.6% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |
| REENTRANT_LOCK | 2.128 | 3.095 | 7.554 | ≈14.1 | 18.530 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |
| SYNCHRONIZED | 2.218 | 3.147 | 9.942 | ≈17.5 | 18.349 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값 |

![초당 10건이 들어오고 한 자리에 10건씩 몰릴 때의 지연 분포](chart-10-10.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

근사 기호가 붙은 백분위는 이 그림의 분포에서 되읽은 값이다. 표의 다른 백분위는 실행마다 따로 구한 뒤 실행 사이 중앙값을 적은 값이므로, 되읽은 값이 최대 칸보다 클 수 있다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE             █▂         n=600
OPTIMISTIC        █▁        n=600
PESSIMISTIC      █▂         n=600
REDIS            █▃         n=600
REENTRANT_LOCK   █▁         n=600
SYNCHRONIZED     █▁         n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC → REDIS → SYNCHRONIZED → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 초당 10건이 들어오고 한 자리에 30건씩 몰린다

30건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 30건은 3000ms 안에 들어온다. 쓰이는 자리는 7개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 2.517 | 3.497 | 6.701 | ≈12.6 | 14.370 | 0.0% | 10 | 예 | — | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |
| OPTIMISTIC | 5.677 | 7.775 | 11.754 | ≈19.6 | 23.009 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 max |
| PESSIMISTIC | 2.512 | 3.746 | 6.803 | ≈13.6 | 17.215 | 0.0% | 10 | 예 | — | 0.0% | — | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 max |
| REDIS | 3.313 | 4.534 | 8.730 | ≈16.5 | 19.864 | 0.0% | 10 | 예 | 21.8% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 max |
| REENTRANT_LOCK | 2.151 | 3.044 | 6.051 | ≈36.8 | 20.645 | 0.0% | 10 | 예 | 10.6% | 0.5% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 p95/max |
| SYNCHRONIZED | 2.343 | 3.096 | 7.583 | ≈12.6 | 14.360 | 0.0% | 10 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | p99 는 표본이 모자라 되읽은 값, 산포 큼 max |

![초당 10건이 들어오고 한 자리에 30건씩 몰릴 때의 지연 분포](chart-10-30.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

근사 기호가 붙은 백분위는 이 그림의 분포에서 되읽은 값이다. 표의 다른 백분위는 실행마다 따로 구한 뒤 실행 사이 중앙값을 적은 값이므로, 되읽은 값이 최대 칸보다 클 수 있다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE             █▁         n=600
OPTIMISTIC        █▁        n=600
PESSIMISTIC      █▁         n=600
REDIS            █▃         n=600
REENTRANT_LOCK   █          n=600
SYNCHRONIZED     █▁         n=600
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC → SYNCHRONIZED → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 초당 100건이 들어오고 한 자리에 1건씩 몰린다

요청마다 다른 자리를 노려 서로 기다릴 일이 없다. 쓰이는 자리는 2000개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 4.536 | 5.208 | 7.435 | 10.518 | 21.020 | 0.0% | 100 | 예 | — | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 max |
| OPTIMISTIC | 4.888 | 5.812 | 8.656 | 13.271 | 30.061 | 0.0% | 100 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| PESSIMISTIC | 4.360 | 5.068 | 7.061 | 10.213 | 25.792 | 0.0% | 100 | 예 | — | 0.0% | — | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 5.131 | 5.847 | 9.401 | 13.872 | 24.901 | 0.0% | 100 | 예 | 8.4% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 4.378 | 4.906 | 6.533 | 10.054 | 18.648 | 0.0% | 100 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p99/max |
| SYNCHRONIZED | 4.381 | 4.996 | 7.492 | 16.223 | 36.883 | 0.0% | 100 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |

![초당 100건이 들어오고 한 자리에 1건씩 몰릴 때의 지연 분포](chart-100-1.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE             ▄█         n=6000
OPTIMISTIC        █         n=6000
PESSIMISTIC      ▆█         n=6000
REDIS             █         n=6000
REENTRANT_LOCK   █▅         n=6000
SYNCHRONIZED     █▇         n=6000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → REDIS (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED → NONE (실격. 불변식 위반)

##### 초당 100건이 들어오고 한 자리에 2건씩 몰린다

2건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 2건은 20ms 안에 들어온다. 쓰이는 자리는 1000개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 1.685 | 4.552 | 6.669 | 9.710 | 20.303 | 0.0% | 100 | 예 | — | 0.0% | 0.0 | 0.0% | 31 | 산포 큼 p95/p99/max |
| OPTIMISTIC | 4.443 | 5.407 | 7.115 | 11.302 | 19.653 | 0.0% | 100 | 예 | 0.4% | 0.4% | 0.0 | 0.0% | 0 | 산포 큼 p99 |
| PESSIMISTIC | 1.900 | 4.591 | 6.098 | 9.378 | 19.621 | 0.0% | 100 | 예 | — | 0.2% | — | 0.0% | 0 | 산포 큼 p99/max |
| REDIS | 2.395 | 5.361 | 8.040 | 12.961 | 26.949 | 0.0% | 100 | 예 | 12.4% | 1.1% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 1.708 | 4.577 | 6.061 | 8.798 | 18.994 | 0.0% | 100 | 예 | 0.5% | 0.4% | 0.0 | 0.0% | 0 | 산포 큼 max |
| SYNCHRONIZED | 1.693 | 4.544 | 6.141 | 9.301 | 22.007 | 0.0% | 100 | 예 | 0.6% | 0.4% | 0.0 | 0.0% | 0 | 산포 큼 p99/max |

![초당 100건이 들어오고 한 자리에 2건씩 몰릴 때의 지연 분포](chart-100-2.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE            ▃█▅         n=6000
OPTIMISTIC       ▂█         n=6000
PESSIMISTIC      █▃         n=6000
REDIS            ██         n=6000
REENTRANT_LOCK  ▃█▄         n=6000
SYNCHRONIZED    ▃█▅         n=6000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → REDIS → NONE (실격. 불변식 위반)

##### 초당 100건이 들어오고 한 자리에 10건씩 몰린다

10건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 10건은 100ms 안에 들어온다. 쓰이는 자리는 200개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 1.677 | 2.143 | 6.003 | 8.031 | 24.044 | 0.0% | 100 | 예 | — | 0.0% | 0.0 | 0.0% | 5 | 산포 큼 max |
| OPTIMISTIC | 4.502 | 7.232 | 40.763 | 146.374 | 229.529 | 0.2% | 100 | 예 | 42.2% | 21.3% | 2.0 | 1.6% | 0 | 산포 큼 p50/p95/p99/max |
| PESSIMISTIC | 1.906 | 2.385 | 5.500 | 7.767 | 18.218 | 0.0% | 100 | 예 | — | 0.1% | — | 0.0% | 0 | 산포 큼 p99 |
| REDIS | 2.387 | 2.940 | 7.083 | 10.890 | 34.864 | 0.0% | 100 | 예 | 35.0% | 2.6% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 1.691 | 2.063 | 5.396 | 7.113 | 16.853 | 0.0% | 100 | 예 | 0.4% | 0.4% | 0.0 | 0.0% | 0 | 산포 큼 p99 |
| SYNCHRONIZED | 1.685 | 2.048 | 5.426 | 7.613 | 20.049 | 0.0% | 100 | 예 | 0.5% | 0.3% | 0.0 | 0.0% | 0 | 산포 큼 p99/max |

![초당 100건이 들어오고 한 자리에 10건씩 몰릴 때의 지연 분포](chart-100-10.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE            ▄█▁         n=6000
OPTIMISTIC       ▃█▅▁       n=6000
PESSIMISTIC      █▁         n=6000
REDIS            █▁         n=6000
REENTRANT_LOCK  ▆█▁         n=6000
SYNCHRONIZED    ▆█▁         n=6000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 초당 100건이 들어오고 한 자리에 30건씩 몰린다

30건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 30건은 300ms 안에 들어온다. 쓰이는 자리는 67개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 1.633 | 1.991 | 3.702 | 6.483 | 21.766 | 0.0% | 100 | 예 | — | 0.0% | 0.0 | 0.0% | 1 | 산포 큼 p95/max |
| OPTIMISTIC | 8.353 | 14.405 | 50.908 | 60.022 | 94.235 | 0.0% | 100 | 예 | 46.7% | 53.6% | 3.0 | 4.9% | 0 | 산포 큼 p50/p99/max |
| PESSIMISTIC | 1.872 | 2.358 | 4.341 | 7.148 | 21.842 | 0.0% | 100 | 예 | — | 0.2% | — | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 2.450 | 3.116 | 19.591 | 300.796 | 530.797 | 1.7% | 100 | 예 | 82.2% | 10.1% | 35.0 | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| REENTRANT_LOCK | 1.665 | 2.015 | 3.692 | 6.372 | 14.254 | 0.0% | 100 | 예 | 0.7% | 0.4% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 1.655 | 1.990 | 3.940 | 6.992 | 16.568 | 0.0% | 100 | 예 | 0.7% | 0.4% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |

![초당 100건이 들어오고 한 자리에 30건씩 몰릴 때의 지연 분포](chart-100-30.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE            █▇▁         n=6000
OPTIMISTIC        ▁█▂▁      n=6000
PESSIMISTIC      █          n=6000
REDIS            █▁         n=6000
REENTRANT_LOCK  ██▁         n=6000
SYNCHRONIZED    █▆▁         n=6000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC → OPTIMISTIC → REDIS → NONE (실격. 불변식 위반)

##### 초당 1000건이 들어오고 한 자리에 1건씩 몰린다

요청마다 다른 자리를 노려 서로 기다릴 일이 없다. 쓰이는 자리는 20000개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 5.163 | 8.454 | 11.438 | 14.794 | 43.976 | 0.0% | 1000 | 예 | — | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 max |
| OPTIMISTIC | 12.832 | 26.027 | 86.406 | 177.782 | 263.901 | 0.7% | 999 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| PESSIMISTIC | 5.375 | 8.399 | 11.631 | 15.725 | 69.345 | 0.0% | 1000 | 예 | — | 0.0% | — | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| REDIS | 6.465 | 9.844 | 19.126 | 25.456 | 42.463 | 0.0% | 999 | 예 | 2.8% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| REENTRANT_LOCK | 5.206 | 8.352 | 11.279 | 15.578 | 57.691 | 0.0% | 1000 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| SYNCHRONIZED | 5.159 | 8.371 | 11.043 | 14.736 | 28.042 | 0.0% | 1000 | 예 | 0.0% | 0.0% | 0.0 | 0.0% | 0 | 산포 큼 p50/p95/p99/max |

![초당 1000건이 들어오고 한 자리에 1건씩 몰릴 때의 지연 분포](chart-1000-1.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE              █▁        n=60000
OPTIMISTIC         ▁█▁      n=60000
PESSIMISTIC       █▃▁       n=60000
REDIS             █▇▅▁▁     n=60000
REENTRANT_LOCK    █▂▁       n=60000
SYNCHRONIZED      █▂▁       n=60000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → REDIS (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 초당 1000건이 들어오고 한 자리에 2건씩 몰린다

2건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 2건은 2ms 안에 들어온다. 쓰이는 자리는 10000개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 11.252 | 25.289 | 79.567 | 226.080 | 371.652 | 1.2% | 999 | 예 | — | 0.0% | 0.0 | 0.0% | 29997 | 산포 큼 p50/p95/p99/max |
| OPTIMISTIC | 12.203 | 45.337 | 136.700 | 261.825 | 411.672 | 2.3% | 996 | 예 | 34.0% | 50.0% | 1.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| PESSIMISTIC | 9.898 | 21.842 | 38.206 | 60.029 | 88.911 | 0.0% | 999 | 예 | — | 50.0% | — | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 12.058 | 26.909 | 81.594 | 1255.570 | 1392.553 | 1.3% | 999 | 예 | 48.7% | 50.0% | 15.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 9.996 | 22.071 | 31.420 | 53.316 | 98.544 | 0.0% | 999 | 예 | 46.2% | 50.0% | 1.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 10.681 | 23.698 | 68.142 | 313.332 | 516.195 | 1.3% | 999 | 예 | 46.7% | 50.0% | 1.0 | 0.0% | 0 | 산포 큼 p50/p95/p99/max |

![초당 1000건이 들어오고 한 자리에 2건씩 몰릴 때의 지연 분포](chart-1000-2.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▂█▁      n=60000
OPTIMISTIC         ▁█▄▁     n=60000
PESSIMISTIC        ▄█▁      n=60000
REDIS              ▁█▁      n=60000
REENTRANT_LOCK     ▄█       n=60000
SYNCHRONIZED       ▃█▁      n=60000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → REDIS (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 초당 1000건이 들어오고 한 자리에 10건씩 몰린다

10건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 10건은 10ms 안에 들어온다. 쓰이는 자리는 2000개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 2.631 | 25.513 | 34.293 | 41.053 | 137.074 | 0.0% | 999 | 예 | — | 0.0% | 0.0 | 0.0% | 5997 | 산포 큼 p50/p95/p99/max |
| OPTIMISTIC | 13.032 | 140.959 | 272.469 | 363.858 | 423.852 | 12.2% | 994 | 예 | 87.6% | 90.0% | 4.0 | 50.0% | 0 | 산포 큼 p95 |
| PESSIMISTIC | 8.482 | 10.987 | 16.826 | 25.106 | 45.216 | 0.0% | 1000 | 예 | — | 90.0% | — | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 2.771 | 21.842 | 41.610 | 50.570 | 72.960 | 0.0% | 999 | 예 | 84.0% | 89.8% | 14.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 2.007 | 15.198 | 29.567 | 52.828 | 97.748 | 0.0% | 999 | 예 | 82.2% | 90.0% | 1.0 | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 1.795 | 15.377 | 23.617 | 36.196 | 63.179 | 0.0% | 998 | 예 | 82.0% | 90.0% | 1.0 | 0.0% | 0 | 산포 큼 p95/p99/max |

![초당 1000건이 들어오고 한 자리에 10건씩 몰릴 때의 지연 분포](chart-1000-10.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▂█▁      n=60000
OPTIMISTIC          ▁▂█▂    n=60000
PESSIMISTIC       ▁█        n=60000
REDIS             ▁▆█       n=60000
REENTRANT_LOCK     █▁       n=60000
SYNCHRONIZED       █▁       n=60000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → SYNCHRONIZED → REDIS → REENTRANT_LOCK → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 초당 1000건이 들어오고 한 자리에 30건씩 몰린다

30건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 30건은 30ms 안에 들어온다. 쓰이는 자리는 667개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 1.526 | 2.573 | 60.633 | 148.182 | 215.240 | 0.1% | 1000 | 예 | — | 0.0% | 0.0 | 0.0% | 2001 | 산포 큼 p50/p95/p99/max |
| OPTIMISTIC | 12.561 | 224.785 | 321.648 | 379.525 | 454.187 | 72.6% | 993 | 예 | 96.0% | 93.8% | 3.0 | 80.8% | 0 |  |
| PESSIMISTIC | 7.148 | 9.691 | 18.553 | 28.626 | 55.320 | 0.0% | 1000 | 예 | — | 96.7% | — | 0.0% | 0 | 산포 큼 p99/max |
| REDIS | 2.478 | 38.589 | 88.417 | 103.659 | 159.528 | 0.0% | 998 | 예 | 92.7% | 90.4% | 31.0 | 0.0% | 0 | 산포 큼 p99/max |
| REENTRANT_LOCK | 1.659 | 23.013 | 38.784 | 50.416 | 94.440 | 0.0% | 999 | 예 | 90.6% | 96.5% | 1.0 | 0.0% | 0 | 산포 큼 p99/max |
| SYNCHRONIZED | 1.650 | 23.501 | 39.010 | 48.500 | 82.783 | 0.0% | 999 | 예 | 90.7% | 95.7% | 1.0 | 0.0% | 0 | 산포 큼 p99 |

![초당 1000건이 들어오고 한 자리에 30건씩 몰릴 때의 지연 분포](chart-1000-30.svg)

가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. 선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE            █▆ ▆▆▁▁     n=60000
OPTIMISTIC          ▁ ▂█    n=60000
PESSIMISTIC       █▅        n=60000
REDIS            ▁▂▃▆█      n=60000
REENTRANT_LOCK    ▁▅█       n=60000
SYNCHRONIZED      ▁▄█       n=60000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → SYNCHRONIZED → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

#### 해석

- 상태: **READY** (iteration 1)
- claim-01: 초당 100건이 들어오고 한 자리에 30건씩 몰리는 조건에서 p95 는 PESSIMISTIC 4.3412ms, REDIS 19.5907ms, OPTIMISTIC 50.9077ms 로 PESSIMISTIC 이 가장 낮다. 순위 기준은 p95 다.
  - PESSIMISTIC 초당 100건 한 자리에 30건 p95=4.3412
  - REDIS 초당 100건 한 자리에 30건 p95=19.5907
  - OPTIMISTIC 초당 100건 한 자리에 30건 p95=50.9077
  - 표시: spread
- claim-02: 초당 100건이 들어오고 한 자리에 30건씩 몰리는 조건에서 REDIS 의 p50 은 3.1158ms 로 PESSIMISTIC 의 2.3584ms 와 가깝지만, p99 는 300.7958ms 와 7.1476ms 로 벌어지고 REDIS 의 tail_ratio 는 96.9652 다.
  - REDIS 초당 100건 한 자리에 30건 p50=3.1158
  - PESSIMISTIC 초당 100건 한 자리에 30건 p50=2.3584
  - REDIS 초당 100건 한 자리에 30건 p99=300.7958
  - PESSIMISTIC 초당 100건 한 자리에 30건 p99=7.1476
  - REDIS 초당 100건 한 자리에 30건 tail_ratio=96.9652
  - 표시: spread
- claim-03: 초당 100건이 들어오고 한 자리에 30건씩 몰리는 조건에서 OPTIMISTIC 의 실패율은 0.0492 이고 PESSIMISTIC 과 REDIS 는 0.0 이며, 예산 초과 비율은 REDIS 0.017, PESSIMISTIC 0.0, OPTIMISTIC 0.0 이다.
  - OPTIMISTIC 초당 100건 한 자리에 30건 failure_rate=0.0492
  - PESSIMISTIC 초당 100건 한 자리에 30건 failure_rate=0.0000
  - REDIS 초당 100건 한 자리에 30건 failure_rate=0.0000
  - REDIS 초당 100건 한 자리에 30건 over_budget_rate=0.0170
  - PESSIMISTIC 초당 100건 한 자리에 30건 over_budget_rate=0.0000
  - OPTIMISTIC 초당 100건 한 자리에 30건 over_budget_rate=0.0000
- claim-05: 초당 100건에서 한 자리에 몰리는 요청 수가 10에서 30으로 가면 REDIS 의 대기 시간 비중은 0.3499 에서 0.8215 로, 요청당 재시도 횟수 p95 는 0.0 에서 35.0 으로 오른다.
  - REDIS 초당 100건 한 자리에 10건 wait_share=0.3499
  - REDIS 초당 100건 한 자리에 30건 wait_share=0.8215
  - REDIS 초당 100건 한 자리에 10건 attempts_p95=0.0000
  - REDIS 초당 100건 한 자리에 30건 attempts_p95=35.0000
- claim-07: 초당 1000건이 들어오고 한 자리에 30건씩 몰리는 조건에서 SYNCHRONIZED 와 REENTRANT_LOCK 은 p95 가 39.0104ms 와 38.7838ms, 대기 시간 비중이 0.9068 과 0.9058 로 서로 거의 같다.
  - SYNCHRONIZED 초당 1000건 한 자리에 30건 p95=39.0104
  - REENTRANT_LOCK 초당 1000건 한 자리에 30건 p95=38.7838
  - SYNCHRONIZED 초당 1000건 한 자리에 30건 wait_share=0.9068
  - REENTRANT_LOCK 초당 1000건 한 자리에 30건 wait_share=0.9058
  - 표시: single_jvm
- claim-08: 초당 1000건이 들어오고 한 자리에 1건만 가는 조건에서 관측 충돌은 양쪽 모두 0.0 인데 p95 는 OPTIMISTIC 86.4062ms, PESSIMISTIC 11.631ms 이고 OPTIMISTIC 의 대기 시간 비중과 요청당 재시도 횟수 p95 는 0.0 이다.
  - OPTIMISTIC 초당 1000건 한 자리에 1건 observed_conflict=0.0000
  - PESSIMISTIC 초당 1000건 한 자리에 1건 observed_conflict=0.0000
  - OPTIMISTIC 초당 1000건 한 자리에 1건 p95=86.4062
  - PESSIMISTIC 초당 1000건 한 자리에 1건 p95=11.6310
  - OPTIMISTIC 초당 1000건 한 자리에 1건 wait_share=0.0000
  - OPTIMISTIC 초당 1000건 한 자리에 1건 attempts_p95=0.0000
  - 표시: spread
- claim-09: 초당 10건이 들어오고 한 자리에 1건만 가는 조건에서 PESSIMISTIC 의 p95 는 25.8983ms 로 OPTIMISTIC 의 18.1696ms 와 REENTRANT_LOCK 의 14.5453ms 보다 높다.
  - PESSIMISTIC 초당 10건 한 자리에 1건 p95=25.8983
  - OPTIMISTIC 초당 10건 한 자리에 1건 p95=18.1696
  - REENTRANT_LOCK 초당 10건 한 자리에 1건 p95=14.5453
  - 표시: spread, sample

**권장: PESSIMISTIC**
- 한정 조건: arrival_rate, crowding, instances, environment
- 근거 주장: claim-01, claim-02, claim-03, claim-09
- 치르는 것: 충돌이 거의 없는 초당 10건·한 자리 1건 조건에서는 p95 25.8983ms 로 OPTIMISTIC 의 18.1696ms 와 REENTRANT_LOCK 의 14.5453ms 보다 느리고, 대기를 데이터베이스 행 잠금에 맡기므로 이 전략의 wait_ms 와 요청당 재시도 횟수가 비어 있어 지연을 대기와 작업으로 분해해 볼 수 없다.

**일반론과 어긋난 칸.** 일반론: 낙관적 락은 잠그지 않으므로 충돌이 없으면 비관적 락보다 지연이 낮다.
- OPTIMISTIC 초당 1000건 한 자리에 1건 observed_conflict=0.0000
- OPTIMISTIC 초당 1000건 한 자리에 1건 attempts_p95=0.0000
- OPTIMISTIC 초당 1000건 한 자리에 1건 wait_share=0.0000
- OPTIMISTIC 초당 1000건 한 자리에 1건 p95=86.4062
- PESSIMISTIC 초당 1000건 한 자리에 1건 p95=11.6310
- OPTIMISTIC 초당 1000건 한 자리에 1건 achieved_rps=999.2032
- 이 조건에서 왜 그런가: 초당 1000건·한 자리 1건 조건에서 OPTIMISTIC 의 관측 충돌은 0.0, 요청당 재시도 횟수 p95 는 0.0, 대기 시간 비중은 0.0 이다. 지연 가운데 기다린 시간도 버린 시도도 없는데 p95 가 86.4062ms 로 PESSIMISTIC 의 11.631ms 보다 높다. 실패율은 0.0 이고 처리한 속도는 999.2032 로 제시한 1000.0 을 따라갔으므로 밀린 요청이 집계에서 빠진 것도 아니다. 남는 출처는 충돌과 무관하게 모든 요청이 치르는 임계 구역의 길이다.
- 일반론이 참이 되는 조건: 같은 전략 짝을 초당 10건·한 자리 1건에서 보면 OPTIMISTIC 의 p95 가 18.1696ms 로 PESSIMISTIC 의 25.8983ms 보다 낮아 일반론이 참이 된다. 들어오는 속도가 낮아 임계 구역 길이의 차이가 지연에 쌓이지 않는 자리다.

한계:
- 측정은 단일 JVM 에서 이루어졌다. 프로필은 인스턴스를 2로 두었지만 표에는 인스턴스가 둘일 때의 값이 없으므로, SYNCHRONIZED 와 REENTRANT_LOCK 을 후보에서 뺀 것은 표의 값이 아니라 그 두 방식의 효력 범위에 근거한 판단이다.
- 모든 수치는 이 하드웨어와 컨테이너에서 나온 값이다. CPU 20개, MySQL 8.4.8, 커넥션 풀 300, REPEATABLE-READ 라는 조건에 묶여 있으므로 절대값을 다른 환경으로 옮길 수 없고 전략 사이의 상대 관계만 읽는다.
- 불변식은 추정이다. 같은 사용자·코트·날짜·시간대의 활성 신청이 한 건이어야 한다는 조건을 업무가 장애로 보는지는 이 측정이 확인하지 않는다.
- 초당 10건인 조건은 요청이 600건뿐이라 p99 와 tail_ratio 가 비어 있다. 그 조건에서는 상위 백분위를 비교할 수 없다.
- 반복 측정 사이 산포가 임계값 10% 를 넘은 통계가 많다. 권장의 근거로 쓴 초당 100건·한 자리 30건 조건에서도 PESSIMISTIC 과 REDIS 의 p95 가 산포 초과에 들어 있어, 두 값의 차이를 그대로 반복 가능한 간격으로 읽을 수 없다.
- PESSIMISTIC 은 wait_ms 와 요청당 재시도 횟수가 비어 있다. 이 전략의 지연을 대기와 작업으로 나누어 비교하는 관찰은 표로 할 수 없다.
- 스코어카드 밖의 경로는 측정에 들어가지 않았다. 표의 REDIS 값은 측정 하네스가 픽스처의 키로 잠근 결과이며, 대상 코드의 Redis 경로를 그대로 돌린 값이 아니다.

| 축 | 대상 | 칸 | 근거 |
| --- | --- | --- | --- |
| scope | — | 4 | 포기하는 것 서술이 초당 10건과 한 자리 1건 조건을 지목해 들어오는 속도와 쏠림을 결론에 붙였고, 한계 서술이 단일 JVM 측정이라 두 JVM 전략을 후보에서 뺀 근거가 표가 아니라는 점과 절대값을 다른 환경으로 옮길 수 없다는 점을 붙였다. 네 한정 조건 모두 목록에만 있지 않고 서술에 반영되었다. |
| divergence | — | 4 | 관측 충돌이 0.0 인데 OPTIMISTIC 의 p95 86.4062ms 가 PESSIMISTIC 의 11.631ms 보다 높은 자리를 지목해 일반론과 어긋나는 방향이 맞고, 과정을 관측 충돌과 요청당 재시도와 대기 시간 비중과 실패율과 처리한 속도에 걸어 남는 출처를 임계 구역 길이로 좁혔으며, 일반론이 참이 되는 자리로 표의 초당 10건·한 자리 1건을 지목했다. |

반론이 지목한 반대 칸:
- claim-01: REDIS 초당 100건 한 자리에 30건 p99; OPTIMISTIC 초당 100건 한 자리에 30건 p99; REDIS 초당 100건 한 자리에 30건 max; OPTIMISTIC 초당 100건 한 자리에 30건 max
- claim-02: REDIS 초당 1000건 한 자리에 30건 tail_ratio; REDIS 초당 1000건 한 자리에 30건 p99; PESSIMISTIC 초당 1000건 한 자리에 30건 p99; REDIS 초당 1000건 한 자리에 30건 p50; PESSIMISTIC 초당 1000건 한 자리에 30건 p50; REDIS 초당 100건 한 자리에 10건 tail_ratio
- claim-04: NONE 초당 10건 한 자리에 2건 violations; NONE 초당 10건 한 자리에 10건 violations; NONE 초당 10건 한 자리에 30건 violations
- claim-05: REDIS 초당 10건 한 자리에 10건 wait_share; REDIS 초당 10건 한 자리에 30건 wait_share; REDIS 초당 10건 한 자리에 10건 attempts_p95; REDIS 초당 10건 한 자리에 30건 attempts_p95; REDIS 초당 1000건 한 자리에 30건 attempts_p95
- claim-06: OPTIMISTIC 초당 1000건 한 자리에 30건 send_lag_p95; OPTIMISTIC 초당 1000건 한 자리에 1건 send_lag_p95
- claim-07: SYNCHRONIZED 초당 1000건 한 자리에 10건 p95; REENTRANT_LOCK 초당 1000건 한 자리에 10건 p95; SYNCHRONIZED 초당 1000건 한 자리에 2건 p99; REENTRANT_LOCK 초당 1000건 한 자리에 2건 p99; SYNCHRONIZED 초당 10건 한 자리에 30건 wait_max; REENTRANT_LOCK 초당 10건 한 자리에 30건 wait_max
- claim-08: OPTIMISTIC 초당 10건 한 자리에 1건 p95; PESSIMISTIC 초당 10건 한 자리에 1건 p95; OPTIMISTIC 초당 100건 한 자리에 1건 p95; PESSIMISTIC 초당 100건 한 자리에 1건 p95; OPTIMISTIC 초당 100건 한 자리에 1건 observed_conflict; PESSIMISTIC 초당 100건 한 자리에 1건 observed_conflict
- claim-09: PESSIMISTIC 초당 100건 한 자리에 1건 p95; OPTIMISTIC 초당 100건 한 자리에 1건 p95; REENTRANT_LOCK 초당 100건 한 자리에 1건 p95; PESSIMISTIC 초당 10건 한 자리에 2건 p95; OPTIMISTIC 초당 10건 한 자리에 2건 p95; PESSIMISTIC 초당 1000건 한 자리에 1건 p95; OPTIMISTIC 초당 1000건 한 자리에 1건 p95

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-02 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 한 사용자는 같은 코트의 같은 날짜 같은 시간대에 대해 활성 상태인 빈자리 알림 신청을 한 건만 가진다. 같은 조건의 활성 신청이 두 건 이상 남아 있으면 위반이다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/AlertService.java:17-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:18-18` |  |
| cand-02 | 양쪽 빨간불 | 측정 | sequential=PASS, breaks_under_crowding=PASS, holds_when_spread=PASS, variant=PASS, variant=PASS | `cand-02.gates.i1.json` |  |
| cand-02 | 실격 전략 | 측정 | NONE | `cand-02.scorecard.json` |  |
| cand-02 | 권장이 칸에서 따라 나오는가 | 추정 | PESSIMISTIC | claim-01, claim-02, claim-03, claim-09 |  |
| cand-02 | 어긋남의 메커니즘 | 추정 | 초당 1000건·한 자리 1건 조건에서 OPTIMISTIC 의 관측 충돌은 0.0, 요청당 재시도 횟수 p95 는 0.0, 대기 시간 비중은 0.0 이다. 지연 가운데 기다린 시간도 버린 시도도 없는데 p95 가 86.4062ms 로 PESSIMISTIC 의 11.631ms 보다 높다. 실패율은 0.0 이고 처리한 속도는 999.2032 로 제시한 1000 | OPTIMISTIC 초당 1000건 한 자리에 1건 observed_conflict=0.0000; OPTIMISTIC 초당 1000건 한 자리에 1건 attempts_p95=0.0000; OPTIMISTIC 초당 1000건 한 자리에 1건 wait_share=0.0000; OPTIMISTIC 초당 1000건 한 자리에 1건 p95=86.4062; PESSIMISTIC 초당 1000건 한 자리에 1건 p95=11.6310; OPTIMISTIC 초당 1000건 한 자리에 1건 achieved_rps=999.2032 |  |

