# 락 벤치마크 리포트 — run `full-01`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\full-01\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개가 서로 다른 자리 7개를 냈다.
- 압축: 자리 7개 가운데 묶음 1개, 폐기 3개, 채점 탈락 0개. 측정까지 간 후보 1개, 상한에 밀린 후보 0개.
- 픽스처 상태: READY 1
- 스코어카드 1개, 빈 칸 0개
- 이 run 에서 탈락시킨 규칙: 없음
- 탈락시킨 적 없는 규칙 (공허 후보): 39개. 여러 run 을 모아 다시 본다.
- 환경: database=mysql, mysql_image=mysql:8.4.8, mysql_version=8.4.8, isolation=REPEATABLE-READ, redis_image=redis:7.4-alpine, hikari_pool=40, java=25.0.5.1, cpus=20

## 압축

발견한 자리를 그 자리가 지키는 불변식으로 묶었다. 데이터 불변식이 없는 자리는 이 측정으로 다룰 수 없어 버렸다.

### 폐기한 자리

| 후보 | 근거 위치 | 이유 |
| --- | --- | --- |
| cand-04 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15` | 이 자리의 위험은 두 키를 잡는 순서가 다른 경로와 맞물려 서로를 기다리며 진행이 멈추는 것이다. 락을 쥔 구간이 수행하는 작업은 본문이 비어 있는 훅이라 요청이 끝난 뒤 어긋날 데이터가 없다. 요청이 끝난 뒤의 데이터 조건을 세는 이 측정으로는 그 위험을 재지 못하므로 버린다. |
| cand-05 | `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16` | 먼저 쥔 키를 놓지 않은 채 작업 도중 다른 키를 추가로 요구해 진행이 막히거나 획득에 실패하는 위험이다. 쥔 구간에서 데이터를 고치지 않으므로 요청이 끝난 뒤 참이어야 할 데이터 조건을 댈 수 없다. 이 측정은 그 위험을 재지 못하므로 버린다. |
| cand-06 | `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:44` | 충돌로 떨어진 시도를 상한과 예산 안에서 다시 올리는 재시도 기구다. 예산이 바닥나면 요청이 실패하지만 실패한 요청은 데이터를 남기지 않아 깨지는 데이터 조건이 없다. 이 경로가 지키는 데이터 조건은 안쪽 시도가 거는 버전 검사가 지키며 그 자리는 묶음에 들어 있다. |

## 후보

### cand-01 — `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe`

#### 발견

- 위치: `src/main/java/com/thinking/tennis/kata/AlertService.java` `subscribe` 14-19행
- 종류: read_modify_write, 일치 3, 세션 [1, 2, 3]
- 자원: alert_subscriptions 행 중 userId, courtId, playDate, timeSlot이 요청과 같고 status = 'WATCHING'인 행
- 왜 깨지는가: 두 요청이 같은 키의 활성 신청을 각자 조회해 둘 다 없음을 보고 나면 두 요청이 모두 persist를 수행해 같은 키의 WATCHING 행이 둘 생긴다.
- 왜 깨지는가: 같은 조건으로 들어온 두 요청이 모두 findActive에서 없음을 보고 각각 persist하면 같은 userId, courtId, playDate, timeSlot 조합의 WATCHING 행이 두 개 남는다.
- 왜 깨지는가: 두 요청이 같은 조건으로 동시에 findActive를 수행하면 둘 다 빈 결과를 받고 각각 persist하여 같은 조건의 WATCHING 신청이 두 행 생긴다.
- 확정된 불변식: 한 사용자가 같은 코트의 같은 날짜, 같은 시간대에 대해 가지는 활성 알림 신청은 하나를 넘지 않는다. 같은 조건의 신청 요청이 여러 번 들어와도 남는 활성 신청은 같은 하나이며, 요청자는 그 하나를 돌려받는다.
- 식별 열: user_id, court_id, play_date, time_slot / 락 키: user_id, court_id, play_date, time_slot
- 같은 불변식을 지키는 자리: cand-01, cand-02, cand-03, cand-07
- 규칙이 허용하는 예외: 종료된 신청은 이 규칙이 세는 대상이 아니다. 같은 조건에 종료 상태로 남은 신청이 있으면 그 조건의 활성 신청을 새로 하나 만들 수 있고, 같은 조건의 전체 행 수는 둘이 되어도 활성 신청은 하나다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertService.java:16-17`

```
        return repository.findActive(command)
                .orElseGet(() -> repository.save(new AlertSubscription(command)))
```

#### 픽스처

- 상태: **READY** (iteration 1)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트의 같은 날짜, 같은 시간대에 대해 가지는 활성 알림 신청은 하나를 넘지 않는다. 같은 조건의 신청 요청이 여러 번 들어와도 남는 활성 신청은 같은 하나이며, 요청자는 그 하나를 돌려받는다.
- 확인 방법: WATCHING 행을 user_id, court_id, play_date, time_slot 으로 묶어 COUNT(*) > 1 인 묶음을 세고, 묶음마다 COUNT(*) - 1 을 위반 수에 더한다. 그다음 회차 동안 성공한 호출이 돌려준 id 를 요청별로 모아 두고, 그 요청 조건의 활성 행이 하나인 경우 돌려받은 id 가 그 행의 id 와 다르면 한 건씩 더 센다. 활성 행이 둘 이상인 묶음은 앞 질의가 이미 세었으므로 두 번 세지 않는다. invoke 경로와 두 변형 경로가 같은 방식으로 id 를 모으므로 전략마다 보는 조건이 같다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id. 코트와 날짜와 시간대는 고정이므로 keyIndex 가 다르면 식별 열 조합 전체가 달라지고 자원도 다르다
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:16-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 신청 자원을 AlertService.subscribe 로 바꾸지만 Redis 스핀 락과 임대 검사를 두른 별도 경로다. 벤치마크의 Redis 전략은 어댑터가 invoke 를 밖에서 감싸므로 이 경로의 획득 포기와 임대 판정은 측정에 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 낙관적 락의 재시도 루프와 대기 예산이다. 재시도와 충돌 셈은 라이브러리가 하므로 변형은 시도 하나만 가리키고, 이 루프의 대기 정책은 측정에 들어가지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 같은 신청 조건으로 잠금 키를 만들어 두 자원을 순서대로 잠그는 발송 경로다. alert_subscriptions 행을 읽거나 쓰지 않고 invoke 경로 밖이므로 측정에 들어가지 않는다.

| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |
| --- | --- | --- | --- |
| OPTIMISTIC | 대상에 있던 코드 | `OptimisticSubscriptionAttempt.subscribe` | — |
| PESSIMISTIC | 대상에 있던 코드 | `PessimisticAlertService.subscribe` | — |

| 게이트 | 결과 | 상세 |
| --- | --- | --- |
| sequential | PASS | 30 keys invoked in sequence |
| breaks_at_full_conflict | PASS | 968 violations in 34 rounds |
| holds_at_zero_conflict | PASS | no violation in 34 rounds |
| variant | PASS | OPTIMISTIC: 20/20건 성공, 위반 0 |
| variant | PASS | PESSIMISTIC: 20/20건 성공, 위반 0 |

정제 이력:
- iteration 1 fixture_gen PASS: 위반 없음

| 축 | 칸 | 근거 |
| --- | --- | --- |
| boundary | 4 | 넘겨받은 여섯 지점이 모두 측정되는 경로 안에 있다. AlertService.java:14 의 @Transactional 과 AlertRepository.java:57 의 `entityManager.persist(subscription);` 은 invoke 가 부르는 service.subscribe 경로이고, PessimisticAlertService.java:14 와 AlertRepository.java:34 의 `entityManager.find(KataUser.class, userId, LockModeType.PESSIMISTIC_WRITE);` 는 PESSIMISTIC 변형이 가리키는 PessimisticAlertService.subscribe 경로, OptimisticSubscriptionAttempt.java:15 의 REQUIRES_NEW 와 AlertRepository.java:38 의 currentUserVersion 네이티브 질의는 OPTIMISTIC 변형이 가리키는 OptimisticSubscriptionAttempt.subscribe 경로다. 지점 목록에 없는 다른 경쟁 경로 셋도 out_of_scope 에 이유와 함께 적혀 있고, DistributedAlertService.java:22-54 가 inner.subscribe 를 Redis 스핀 락으로 감싼다는 점, OptimisticAlertService.java:37-63 이 재시도 루프와 예산만 들고 있다는 점, AlertDispatchService.java:15-21 이 alert_subscriptions 행을 건드리지 않고 OrderedLockFacade 로 두 잠금 키만 잡는다는 점이 코드와 맞다. 설명되지 않은 지점이 없다. |
| key_scope | 4 | lock_key 가 "user_id, court_id, play_date, time_slot"이고 불변식이 행을 가리키는 식별 열도 같은 네 열이다. 픽스처의 key 가 `request.userId() + ":" + request.courtId() + ":" + request.playDate() + ":" + request.timeSlot()` 로 그 네 열을 그대로 쓰고, check 의 duplicates 질의도 `GROUP BY user_id, court_id, play_date, time_slot` 으로 같은 묶음을 센다. 키가 불변식보다 넓지도 좁지도 않다. key_index_changes 가 "user_id"만 바뀌고 코트와 날짜와 시간대는 고정이라고 적었고, request 가 `new SubscribeCommand(keyIndex + 1, COURT, PLAY_DATE, SLOT)` 로 userId 만 keyIndex 에서 받고 COURT·PLAY_DATE·SLOT 은 상수 필드를 쓰는 것이 코드에서 확인된다. |
| section_shape | 4 | 경로를 읽어 얻는 잠금을 세면 네 자리이고 acquisitions 에 네 자리가 다 올라와 있다. PessimisticAlertService.java:16 이 부르는 AlertRepository.java:33-35 의 PESSIMISTIC_WRITE 행 잠금, OptimisticSubscriptionAttempt.java:18 이 부르는 AlertRepository.java:44-53 의 조건부 UPDATE 가 잡는 같은 kata_users 행의 쓰기 잠금, 두 경로와 invoke 가 공통으로 밟는 AlertRepository.java:56-59 의 persist 행 잠금, 그리고 어댑터가 밖에서 감싸는 픽스처의 invoke(63-65)다. currentUserVersion(AlertRepository.java:37-42)은 평범한 SELECT 로 잠금을 얻지 않으므로 빠진 것이 아니다. held_work 가 어댑터 경로는 invoke 전체, 비관적 락은 행 잠금 시점부터 커밋까지, 낙관적 락은 version UPDATE 부터 그 시도의 커밋까지로 구간을 갈라 적었고, 그 가운데 불변식이 요구하지 않는 쓰기인 version 증가를 beyond_invariant 로 떼어 놓았다. 잠금이 둘 이상인데 reversed_order_paths 가 빈 배열인 점도 코드와 맞다. 두 변형 모두 kata_users 행을 먼저 잡고 alert_subscriptions 를 persist 하므로 순서가 하나뿐이고, AlertDispatchService 가 쓰는 OrderedLockFacade.inOrder 는 LockOrder.GLOBAL 에서 planned 를 GLOBAL_ORDER 로 정렬하며 다른 자원을 대상으로 한다. |
| equivalence | 4 | 변형 둘의 extra_work 가 '없음'이 아니고 늘어나는 호출 수가 드러난다. PESSIMISTIC 은 `repository.lockUserForUpdate(command.userId());` 로 kata_users 행을 PESSIMISTIC_WRITE 로 읽는 왕복이 하나 더 있고 그 뒤 findActive 와 save 는 AlertService.subscribe 와 같은 코드라는 점이 PessimisticAlertService.java:16-19 와 AlertService.java:16-18 대조로 확인된다. OPTIMISTIC 은 currentUserVersion 조회와 advanceUserVersion 의 조건부 UPDATE 둘이 더 있고 시도마다 되풀이되며 전파가 REQUIRES_NEW 라고 적었고, OptimisticSubscriptionAttempt.java:15-23 이 그대로다. extra_work_metric 도 각각 지목했다. 비관적 락은 그 왕복이 모든 요청에 더해져 지연 분포와 처리량에 섞인다고, 낙관적 락은 버려진 시도의 조회와 UPDATE 가 지연에 들어가고 version 비교 실패가 충돌로 세어진다고 적었다. |

#### 스코어카드

- 커버리지: 기대 72칸, 측정 72칸, 빈 칸 0개, 통과
- 실격 (불변식 위반): NONE

##### 동시 요청 2건, 한 자리에 1건씩, 자리 2개

요청이 저마다 다른 자리를 노려 서로 기다릴 일이 없다. 같은 조건을 충돌율로 적으면 0.0이다. 이 조건에서 측정된 처리량은 초당 148건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 4.640 | 5.915 | 8.808 | 12.616 | 26.209 | 0.0% | 2.0 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p50/p95/max |
| OPTIMISTIC | 10.255 | 13.829 | 19.628 | 30.259 | 43.149 | 0.0% | 2.2 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 4.698 | 6.010 | 8.382 | 11.881 | 17.012 | 0.0% | 2.0 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 8.109 | 13.056 | 23.148 | 31.444 | 72.794 | 0.0% | 2.4 | 4.9% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 8.396 | 11.799 | 17.710 | 21.865 | 32.781 | 0.0% | 1.8 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| SYNCHRONIZED | 7.725 | 12.226 | 18.688 | 22.844 | 62.521 | 0.0% | 1.9 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE             ▁█         n=3000
OPTIMISTIC         █        n=3000
PESSIMISTIC       █         n=3000
REDIS             ▁█▁       n=3000
REENTRANT_LOCK    ▂█        n=3000
SYNCHRONIZED      ▁█        n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → REDIS → NONE (실격. 불변식 위반)

##### 동시 요청 2건, 한 자리에 1건씩, 자리 2개

요청이 저마다 다른 자리를 노려 서로 기다릴 일이 없다. 같은 조건을 충돌율로 적으면 0.1이다. 이 조건에서 측정된 처리량은 초당 133건이다.

충돌율 0.1는 같은 자리를 노리는 요청이 둘 미만이 되어 설계 충돌율 0.0으로 떨어진다. 자리가 갈리는 조건과 같게 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 4.384 | 5.587 | 7.848 | 10.413 | 19.934 | 0.0% | 1.9 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| OPTIMISTIC | 9.946 | 13.881 | 21.075 | 26.531 | 38.565 | 0.0% | 1.9 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 5.265 | 11.723 | 17.440 | 22.267 | 33.546 | 0.0% | 2.2 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| REDIS | 9.143 | 12.936 | 20.727 | 30.447 | 48.273 | 0.0% | 2.4 | 4.3% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| REENTRANT_LOCK | 8.314 | 11.949 | 18.055 | 22.215 | 34.176 | 0.0% | 1.9 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 8.758 | 13.967 | 29.519 | 37.203 | 48.847 | 0.0% | 2.7 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p50/p95/p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE             ▁█         n=3000
OPTIMISTIC         █▁       n=3000
PESSIMISTIC       ▅█        n=3000
REDIS              █        n=3000
REENTRANT_LOCK    ▁█        n=3000
SYNCHRONIZED      ▁█▂       n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC (앞과 동률. p50 차이가 산포 안) → REDIS → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 동시 요청 2건, 한 자리에 1건씩, 자리 2개

요청이 저마다 다른 자리를 노려 서로 기다릴 일이 없다. 같은 조건을 충돌율로 적으면 0.5이다. 이 조건에서 측정된 처리량은 초당 151건이다.

충돌율 0.5는 같은 자리를 노리는 요청이 둘 미만이 되어 설계 충돌율 0.0으로 떨어진다. 자리가 갈리는 조건과 같게 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 4.204 | 6.124 | 18.865 | 27.596 | 87.822 | 0.0% | 3.5 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| OPTIMISTIC | 9.900 | 13.829 | 20.865 | 27.269 | 44.763 | 0.0% | 2.0 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 9.134 | 13.253 | 20.185 | 27.947 | 55.695 | 0.0% | 2.2 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 8.998 | 12.800 | 19.837 | 35.123 | 52.837 | 0.0% | 2.7 | 4.4% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 8.590 | 11.935 | 18.778 | 25.218 | 46.283 | 0.0% | 2.1 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| SYNCHRONIZED | 8.423 | 11.723 | 19.892 | 30.144 | 437.608 | 0.2% | 2.6 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE             ▃█▆▁       n=3000
OPTIMISTIC         █        n=3000
PESSIMISTIC        █▁       n=3000
REDIS              █        n=3000
REENTRANT_LOCK    ▁█        n=3000
SYNCHRONIZED      ▂█        n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): REENTRANT_LOCK → OPTIMISTIC → PESSIMISTIC (앞과 동률. p50 차이가 산포 안) → REDIS (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED → NONE (실격. 불변식 위반)

##### 동시 요청 2건, 한 자리에 2건씩, 자리 1개

2건 가운데 2건이 같은 자리를 노리고 나머지는 저마다 다른 자리를 노린다. 같은 조건을 충돌율로 적으면 1.0이다. 이 조건에서 측정된 처리량은 초당 174건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 8.685 | 12.860 | 19.564 | 23.733 | 41.969 | 0.0% | 1.8 | — | 100.0% | 0.0% | 0.0% | 1500 | 산포 큼 p99/max |
| OPTIMISTIC | 9.599 | 21.056 | 27.624 | 46.600 | 91.060 | 0.0% | 2.2 | 35.3% | 100.0% | 50.0% | 0.0% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 8.759 | 11.435 | 16.000 | 25.563 | 47.198 | 0.0% | 2.2 | — | 100.0% | 50.0% | 0.0% | 0 | 산포 큼 p99/max |
| REDIS | 8.712 | 13.999 | 21.736 | 40.654 | 62.088 | 0.0% | 2.9 | 50.2% | 100.0% | 50.0% | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| REENTRANT_LOCK | 8.047 | 10.880 | 17.404 | 25.625 | 46.532 | 0.0% | 2.4 | 45.5% | 100.0% | 50.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 7.875 | 10.778 | 15.114 | 29.564 | 50.415 | 0.0% | 2.7 | 45.4% | 100.0% | 50.0% | 0.0% | 0 | 산포 큼 p95/p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE              ▁█        n=3000
OPTIMISTIC         ██       n=3000
PESSIMISTIC       ▁█        n=3000
REDIS             ▂█▂▁      n=3000
REENTRANT_LOCK    ▃█        n=3000
SYNCHRONIZED      ▄█        n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → REDIS (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC (앞과 동률. p50 차이가 산포 안) → NONE (실격. 불변식 위반)

##### 동시 요청 10건, 한 자리에 1건씩, 자리 10개

요청이 저마다 다른 자리를 노려 서로 기다릴 일이 없다. 같은 조건을 충돌율로 적으면 0.0이다. 이 조건에서 측정된 처리량은 초당 485건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 10.616 | 21.493 | 27.150 | 29.493 | 39.677 | 0.0% | 1.4 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| OPTIMISTIC | 12.981 | 24.480 | 30.558 | 39.819 | 77.180 | 0.0% | 1.6 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 11.566 | 21.687 | 27.212 | 29.760 | 33.209 | 0.0% | 1.4 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| REDIS | 11.351 | 21.351 | 25.656 | 27.631 | 32.907 | 0.0% | 1.3 | 3.8% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| REENTRANT_LOCK | 10.094 | 19.815 | 25.215 | 28.512 | 32.935 | 0.0% | 1.4 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| SYNCHRONIZED | 10.943 | 20.109 | 24.819 | 26.775 | 52.068 | 0.0% | 1.3 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▃█       n=3000
OPTIMISTIC         ▁█       n=3000
PESSIMISTIC        ▃█       n=3000
REDIS              ▄█       n=3000
REENTRANT_LOCK     █▇       n=3000
SYNCHRONIZED       ▇█       n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REDIS → REENTRANT_LOCK → PESSIMISTIC → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 동시 요청 10건, 한 자리에 1건씩, 자리 10개

요청이 저마다 다른 자리를 노려 서로 기다릴 일이 없다. 같은 조건을 충돌율로 적으면 0.1이다. 이 조건에서 측정된 처리량은 초당 487건이다.

충돌율 0.1는 같은 자리를 노리는 요청이 둘 미만이 되어 설계 충돌율 0.0으로 떨어진다. 자리가 갈리는 조건과 같게 읽는다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 10.927 | 21.619 | 28.046 | 30.499 | 34.368 | 0.0% | 1.4 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| OPTIMISTIC | 12.735 | 24.279 | 29.761 | 36.453 | 41.822 | 0.0% | 1.5 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 11.544 | 22.055 | 26.903 | 31.449 | 35.763 | 0.0% | 1.4 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| REDIS | 10.425 | 21.768 | 33.711 | 60.656 | 65.893 | 0.0% | 2.8 | 4.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 10.511 | 19.900 | 26.225 | 28.403 | 30.770 | 0.0% | 1.4 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99 |
| SYNCHRONIZED | 10.550 | 20.069 | 26.433 | 28.317 | 36.946 | 0.0% | 1.4 | 0.0% | 0.0% | 0.0% | 0.0% | 0 |  |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▄█       n=3000
OPTIMISTIC         ▁█       n=3000
PESSIMISTIC        ▃█       n=3000
REDIS              ▃█       n=3000
REENTRANT_LOCK     ██       n=3000
SYNCHRONIZED       ██       n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC → OPTIMISTIC → REDIS → NONE (실격. 불변식 위반)

##### 동시 요청 10건, 한 자리에 5건씩, 자리 6개

10건 가운데 5건이 같은 자리를 노리고 나머지는 저마다 다른 자리를 노린다. 같은 조건을 충돌율로 적으면 0.5이다. 이 조건에서 측정된 처리량은 초당 405건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 10.038 | 21.550 | 27.727 | 34.040 | 38.197 | 0.0% | 1.6 | — | 50.0% | 0.0% | 0.0% | 1200 | 산포 큼 p99/max |
| OPTIMISTIC | 12.166 | 24.410 | 69.104 | 87.243 | 166.888 | 0.0% | 3.6 | 47.9% | 50.0% | 40.0% | 0.0% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 10.871 | 20.220 | 27.114 | 32.672 | 36.756 | 0.0% | 1.6 | — | 50.0% | 40.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 10.188 | 21.117 | 43.156 | 48.877 | 70.341 | 0.0% | 2.3 | 52.4% | 50.0% | 40.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REENTRANT_LOCK | 9.848 | 18.623 | 26.760 | 33.042 | 39.941 | 0.0% | 1.8 | 42.1% | 50.0% | 40.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 9.570 | 18.829 | 27.840 | 36.701 | 49.819 | 0.0% | 1.9 | 42.1% | 50.0% | 40.0% | 0.0% | 0 | 산포 큼 p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▃█       n=3000
OPTIMISTIC         ▃█▃      n=3000
PESSIMISTIC        ▇█       n=3000
REDIS              ▅█       n=3000
REENTRANT_LOCK     █▅       n=3000
SYNCHRONIZED       █▅       n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 동시 요청 10건, 한 자리에 10건씩, 자리 1개

10건 가운데 10건이 같은 자리를 노리고 나머지는 저마다 다른 자리를 노린다. 같은 조건을 충돌율로 적으면 1.0이다. 이 조건에서 측정된 처리량은 초당 385건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 9.766 | 22.071 | 27.619 | 33.652 | 40.614 | 0.0% | 1.5 | — | 100.0% | 0.0% | 0.0% | 2700 | 산포 큼 p99/max |
| OPTIMISTIC | 11.140 | 68.214 | 83.803 | 102.901 | 136.197 | 0.0% | 1.5 | 88.2% | 100.0% | 90.0% | 50.0% | 0 | 산포 큼 p95/p99/max |
| PESSIMISTIC | 9.677 | 17.232 | 24.346 | 33.926 | 41.673 | 0.0% | 2.0 | — | 100.0% | 90.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 7.936 | 39.365 | 66.982 | 75.084 | 87.954 | 0.0% | 1.9 | 91.3% | 100.0% | 90.0% | 0.0% | 0 | 산포 큼 p99/max |
| REENTRANT_LOCK | 8.367 | 18.550 | 27.399 | 33.982 | 40.040 | 0.0% | 1.8 | 85.6% | 100.0% | 90.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 8.224 | 18.911 | 34.214 | 49.753 | 59.866 | 0.0% | 2.6 | 85.8% | 100.0% | 90.0% | 0.0% | 0 | 산포 큼 p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▃█       n=3000
OPTIMISTIC         ▁▂█      n=3000
PESSIMISTIC        █▃       n=3000
REDIS              ▃█▅      n=3000
REENTRANT_LOCK    ▁█▆       n=3000
SYNCHRONIZED      ▁█▇       n=3000
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → REDIS → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 동시 요청 30건, 한 자리에 1건씩, 자리 30개

요청이 저마다 다른 자리를 노려 서로 기다릴 일이 없다. 같은 조건을 충돌율로 적으면 0.0이다. 이 조건에서 측정된 처리량은 초당 1178건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 15.878 | 31.273 | 38.093 | 43.998 | 44.334 | 0.0% | 1.4 | — | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |
| OPTIMISTIC | 16.647 | 33.875 | 47.310 | 104.528 | 104.763 | 0.0% | 3.0 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| PESSIMISTIC | 15.633 | 29.943 | 35.674 | 37.327 | 37.638 | 0.0% | 1.3 | — | 0.0% | 0.0% | 0.0% | 0 |  |
| REDIS | 14.665 | 28.021 | 35.209 | 40.570 | 40.656 | 0.0% | 1.6 | 3.8% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p50/p95/p99/max |
| REENTRANT_LOCK | 13.895 | 26.169 | 34.988 | 37.981 | 38.337 | 0.0% | 1.5 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p99/max |
| SYNCHRONIZED | 13.108 | 25.161 | 31.803 | 32.424 | 32.606 | 0.0% | 1.3 | 0.0% | 0.0% | 0.0% | 0.0% | 0 | 산포 큼 p95/p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE                █       n=3060
OPTIMISTIC          █       n=3060
PESSIMISTIC         █       n=3060
REDIS               █       n=3060
REENTRANT_LOCK      █       n=3060
SYNCHRONIZED       ▁█       n=3060
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → PESSIMISTIC → REENTRANT_LOCK → REDIS (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 동시 요청 30건, 한 자리에 3건씩, 자리 28개

30건 가운데 3건이 같은 자리를 노리고 나머지는 저마다 다른 자리를 노린다. 같은 조건을 충돌율로 적으면 0.1이다. 이 조건에서 측정된 처리량은 초당 1027건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 13.869 | 29.370 | 35.120 | 37.295 | 37.799 | 0.0% | 1.3 | — | 10.0% | 0.0% | 0.0% | 204 |  |
| OPTIMISTIC | 16.639 | 30.564 | 45.717 | 55.926 | 66.090 | 0.0% | 1.8 | 7.7% | 10.0% | 6.7% | 0.0% | 0 | 산포 큼 p95 |
| PESSIMISTIC | 15.018 | 29.292 | 37.401 | 38.637 | 44.087 | 0.0% | 1.3 | — | 10.0% | 6.7% | 0.0% | 0 | 산포 큼 p95/p99/max |
| REDIS | 15.158 | 27.392 | 33.545 | 40.169 | 47.900 | 0.0% | 1.5 | 11.3% | 10.0% | 6.7% | 0.0% | 0 | 산포 큼 p95 |
| REENTRANT_LOCK | 13.571 | 26.703 | 31.858 | 33.080 | 36.670 | 0.0% | 1.2 | 6.9% | 10.0% | 6.7% | 0.0% | 0 | 산포 큼 p99/max |
| SYNCHRONIZED | 12.878 | 23.837 | 30.231 | 32.239 | 36.394 | 0.0% | 1.4 | 6.9% | 10.0% | 6.7% | 0.0% | 0 | 산포 큼 p50/p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE                █       n=3060
OPTIMISTIC          █       n=3060
PESSIMISTIC         █       n=3060
REDIS               █       n=3060
REENTRANT_LOCK      █       n=3060
SYNCHRONIZED       ▁█       n=3060
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): SYNCHRONIZED → REENTRANT_LOCK (앞과 동률. p50 차이가 산포 안) → PESSIMISTIC → REDIS (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → NONE (실격. 불변식 위반)

##### 동시 요청 30건, 한 자리에 15건씩, 자리 16개

30건 가운데 15건이 같은 자리를 노리고 나머지는 저마다 다른 자리를 노린다. 같은 조건을 충돌율로 적으면 0.5이다. 이 조건에서 측정된 처리량은 초당 658건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 13.306 | 25.297 | 39.658 | 61.413 | 61.916 | 0.0% | 2.4 | — | 50.0% | 0.0% | 0.0% | 1428 | 산포 큼 p99/max |
| OPTIMISTIC | 15.952 | 34.380 | 95.239 | 107.561 | 113.109 | 0.0% | 3.3 | 68.8% | 50.0% | 46.7% | 33.3% | 0 | 산포 큼 p99/max |
| PESSIMISTIC | 14.417 | 28.655 | 41.449 | 46.698 | 57.955 | 0.0% | 1.6 | — | 50.0% | 46.7% | 0.0% | 0 | 산포 큼 p99/max |
| REDIS | 13.325 | 26.626 | 101.669 | 111.433 | 129.579 | 0.0% | 4.3 | 70.9% | 50.0% | 46.7% | 0.0% | 0 | 산포 큼 p99/max |
| REENTRANT_LOCK | 13.001 | 25.880 | 46.319 | 55.307 | 77.552 | 0.0% | 2.1 | 55.8% | 50.0% | 46.7% | 0.0% | 0 | 산포 큼 p95/p99/max |
| SYNCHRONIZED | 12.136 | 25.088 | 47.552 | 60.655 | 68.371 | 0.0% | 2.4 | 55.8% | 50.0% | 46.7% | 0.0% | 0 | 산포 큼 p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE                █       n=3060
OPTIMISTIC          █▆      n=3060
PESSIMISTIC         █       n=3060
REDIS              ▁█▃▁     n=3060
REENTRANT_LOCK     ▁█       n=3060
SYNCHRONIZED       ▁█       n=3060
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → REENTRANT_LOCK → SYNCHRONIZED (앞과 동률. p50 차이가 산포 안) → OPTIMISTIC → REDIS → NONE (실격. 불변식 위반)

##### 동시 요청 30건, 한 자리에 30건씩, 자리 1개

30건 가운데 30건이 같은 자리를 노리고 나머지는 저마다 다른 자리를 노린다. 같은 조건을 충돌율로 적으면 1.0이다. 이 조건에서 측정된 처리량은 초당 560건이다.

| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 꼬리 비율 | 대기 비중 | 설계 충돌 | 관측 충돌 | 실패 | 위반 | 표시 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NONE | 12.329 | 23.487 | 31.051 | 33.627 | 33.894 | 0.0% | 1.4 | — | 100.0% | 0.0% | 0.0% | 2958 | 산포 큼 p50/p95/p99/max |
| OPTIMISTIC | 13.783 | 115.753 | 145.173 | 154.366 | 162.043 | 0.0% | 1.3 | 96.7% | 100.0% | 96.7% | 83.3% | 0 | 산포 큼 p95/p99/max |
| PESSIMISTIC | 11.937 | 30.241 | 45.517 | 51.439 | 60.657 | 0.0% | 1.7 | — | 100.0% | 96.7% | 0.0% | 0 | 산포 큼 p99/max |
| REDIS | 5.316 | 85.249 | 165.466 | 183.952 | 201.075 | 0.1% | 2.1 | 97.2% | 100.0% | 96.7% | 0.0% | 0 | 산포 큼 p50 |
| REENTRANT_LOCK | 8.411 | 35.881 | 59.828 | 68.957 | 87.917 | 0.0% | 2.0 | 94.5% | 100.0% | 96.7% | 0.0% | 0 | 산포 큼 max |
| SYNCHRONIZED | 8.240 | 32.552 | 53.316 | 63.625 | 73.236 | 0.0% | 1.9 | 94.4% | 100.0% | 96.7% | 0.0% | 0 | 산포 큼 p99/max |

지연 분포. 구간 경계 ms: 0, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 이상

```
NONE               ▁█       n=3060
OPTIMISTIC           ▁█     n=3060
PESSIMISTIC        ▂█       n=3060
REDIS             ▁▁▄▇█     n=3060
REENTRANT_LOCK     ▂█▃      n=3060
SYNCHRONIZED       ▂█▁      n=3060
```

순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): PESSIMISTIC → SYNCHRONIZED → REENTRANT_LOCK → OPTIMISTIC → REDIS → NONE (실격. 불변식 위반)

#### 해석

- 상태: **READY** (iteration 2)
- claim-01: 동시 요청 30, 충돌율 1.0에서 PESSIMISTIC의 p95 45.5171 ms는 SYNCHRONIZED 53.316 ms, REENTRANT_LOCK 59.8285 ms, OPTIMISTIC 145.1725 ms, REDIS 165.466 ms보다 낮다.
  - PESSIMISTIC 동시 30건 자리 1개 p95=45.5171
  - SYNCHRONIZED 동시 30건 자리 1개 p95=53.3160
  - REENTRANT_LOCK 동시 30건 자리 1개 p95=59.8285
  - OPTIMISTIC 동시 30건 자리 1개 p95=145.1725
  - REDIS 동시 30건 자리 1개 p95=165.4660
  - 표시: spread
- claim-02: 동시 요청 수만 한 단계 낮춘 동시 요청 10, 충돌율 1.0에서도 PESSIMISTIC의 p95 24.3456 ms와 p50 17.2324 ms가 REENTRANT_LOCK 27.3994 ms, SYNCHRONIZED 34.2141 ms, REDIS 66.9824 ms, OPTIMISTIC 83.8026 ms보다 낮다.
  - PESSIMISTIC 동시 10건 자리 1개 p95=24.3456
  - PESSIMISTIC 동시 10건 자리 1개 p50=17.2324
  - REENTRANT_LOCK 동시 10건 자리 1개 p95=27.3994
  - SYNCHRONIZED 동시 10건 자리 1개 p95=34.2141
  - REDIS 동시 10건 자리 1개 p95=66.9824
  - OPTIMISTIC 동시 10건 자리 1개 p95=83.8026
  - 표시: spread
- claim-03: 충돌율만 한 단계 낮춘 동시 요청 30, 충돌율 0.5에서도 PESSIMISTIC의 p95 41.4491 ms가 REENTRANT_LOCK 46.3188 ms, SYNCHRONIZED 47.5523 ms, OPTIMISTIC 95.2392 ms, REDIS 101.6686 ms보다 낮다.
  - PESSIMISTIC 동시 30건 자리 16개 p95=41.4491
  - REENTRANT_LOCK 동시 30건 자리 16개 p95=46.3188
  - SYNCHRONIZED 동시 30건 자리 16개 p95=47.5523
  - OPTIMISTIC 동시 30건 자리 16개 p95=95.2392
  - REDIS 동시 30건 자리 16개 p95=101.6686
  - 표시: spread
- claim-04: 충돌율 1.0에서 PESSIMISTIC의 1위는 동시 요청 2에서 뒤집힌다. 동시 요청 10에서는 PESSIMISTIC의 p95 24.3456 ms가 SYNCHRONIZED 34.2141 ms보다 낮지만, 동시 요청 2에서는 SYNCHRONIZED가 p95 15.1139 ms와 p50 10.7784 ms로 PESSIMISTIC의 15.9998 ms와 11.4347 ms보다 낮다.
  - PESSIMISTIC 동시 10건 자리 1개 p95=24.3456
  - SYNCHRONIZED 동시 10건 자리 1개 p95=34.2141
  - SYNCHRONIZED 동시 2건 자리 1개 p95=15.1139
  - PESSIMISTIC 동시 2건 자리 1개 p95=15.9998
  - SYNCHRONIZED 동시 2건 자리 1개 p50=10.7784
  - PESSIMISTIC 동시 2건 자리 1개 p50=11.4347
  - 표시: spread
- claim-05: 동시 요청 30에서 PESSIMISTIC의 1위는 충돌율 0.5에서 0.1로 내려가면 뒤집힌다. 충돌율 0.5에서는 p95 41.4491 ms로 SYNCHRONIZED 47.5523 ms보다 낮지만, 충돌율 0.1에서는 37.4014 ms로 SYNCHRONIZED 30.2311 ms, REENTRANT_LOCK 31.858 ms, REDIS 33.5452 ms보다 높다.
  - PESSIMISTIC 동시 30건 자리 16개 p95=41.4491
  - SYNCHRONIZED 동시 30건 자리 16개 p95=47.5523
  - PESSIMISTIC 동시 30건 자리 28개 p95=37.4014
  - SYNCHRONIZED 동시 30건 자리 28개 p95=30.2311
  - REENTRANT_LOCK 동시 30건 자리 28개 p95=31.8580
  - REDIS 동시 30건 자리 28개 p95=33.5452
  - 표시: spread
- claim-06: 동시 요청 2에서는 충돌율 0.0과 0.1 두 조건 모두 PESSIMISTIC의 p50이 가장 낮아 6.0099 ms와 11.7234 ms이고, 같은 조건의 REENTRANT_LOCK은 11.7994 ms와 11.9494 ms, SYNCHRONIZED는 12.2258 ms와 13.9673 ms다.
  - PESSIMISTIC 동시 2건 자리 2개 p50=6.0099
  - REENTRANT_LOCK 동시 2건 자리 2개 p50=11.7994
  - SYNCHRONIZED 동시 2건 자리 2개 p50=12.2258
  - PESSIMISTIC 동시 2건 자리 2개 p50=11.7234
  - REENTRANT_LOCK 동시 2건 자리 2개 p50=11.9494
  - SYNCHRONIZED 동시 2건 자리 2개 p50=13.9673
  - 표시: spread
- claim-07: 동시 요청 10에서 충돌율 0.0과 0.1과 0.5 세 조건 모두 REENTRANT_LOCK의 p50이 19.8146 ms, 19.8998 ms, 18.6233 ms로 SYNCHRONIZED의 20.1091 ms, 20.0694 ms, 18.8286 ms보다 낮다.
  - REENTRANT_LOCK 동시 10건 자리 10개 p50=19.8146
  - SYNCHRONIZED 동시 10건 자리 10개 p50=20.1091
  - REENTRANT_LOCK 동시 10건 자리 10개 p50=19.8998
  - SYNCHRONIZED 동시 10건 자리 10개 p50=20.0694
  - REENTRANT_LOCK 동시 10건 자리 6개 p50=18.6233
  - SYNCHRONIZED 동시 10건 자리 6개 p50=18.8286
- claim-08: 동시 요청 30, 충돌율 0.1 이하 두 조건에서는 SYNCHRONIZED의 p50이 25.161 ms와 23.8365 ms, p95가 31.8026 ms와 30.2311 ms로 REENTRANT_LOCK의 p50 26.1687 ms와 26.7027 ms, p95 34.9881 ms와 31.858 ms보다 낮다.
  - SYNCHRONIZED 동시 30건 자리 30개 p50=25.1610
  - SYNCHRONIZED 동시 30건 자리 30개 p95=31.8026
  - REENTRANT_LOCK 동시 30건 자리 30개 p50=26.1687
  - REENTRANT_LOCK 동시 30건 자리 30개 p95=34.9881
  - SYNCHRONIZED 동시 30건 자리 28개 p50=23.8365
  - SYNCHRONIZED 동시 30건 자리 28개 p95=30.2311
  - REENTRANT_LOCK 동시 30건 자리 28개 p50=26.7027
  - REENTRANT_LOCK 동시 30건 자리 28개 p95=31.8580
  - 표시: spread
- claim-09: OPTIMISTIC의 failure_rate는 동시 요청 2, 충돌율 1.0과 동시 요청 10, 충돌율 0.5와 동시 요청 30, 충돌율 0.1에서 모두 0.0이고, 동시 요청 10, 충돌율 1.0에서 0.5, 동시 요청 30, 충돌율 0.5에서 0.3333, 동시 요청 30, 충돌율 1.0에서 0.833으로 올라간다.
  - OPTIMISTIC 동시 2건 자리 1개 failure_rate=0.0000
  - OPTIMISTIC 동시 10건 자리 6개 failure_rate=0.0000
  - OPTIMISTIC 동시 30건 자리 28개 failure_rate=0.0000
  - OPTIMISTIC 동시 10건 자리 1개 failure_rate=0.5000
  - OPTIMISTIC 동시 30건 자리 16개 failure_rate=0.3333
  - OPTIMISTIC 동시 30건 자리 1개 failure_rate=0.8330
- claim-10: OPTIMISTIC이 요청을 잃는 동시 요청 10, 충돌율 1.0과 동시 요청 30, 충돌율 1.0에서 나머지 네 전략의 failure_rate는 모두 0.0이다.
  - PESSIMISTIC 동시 10건 자리 1개 failure_rate=0.0000
  - PESSIMISTIC 동시 30건 자리 1개 failure_rate=0.0000
  - SYNCHRONIZED 동시 30건 자리 1개 failure_rate=0.0000
  - REENTRANT_LOCK 동시 30건 자리 1개 failure_rate=0.0000
  - REDIS 동시 30건 자리 1개 failure_rate=0.0000
- claim-11: 지연 예산 200 ms를 넘긴 요청이 나온 측정 조건은 SYNCHRONIZED 동시 요청 2, 충돌율 0.5의 over_budget_rate 0.002와 REDIS 동시 요청 30, 충돌율 1.0의 0.001 둘뿐이고, 그 이웃 조건은 모두 0.0이다.
  - SYNCHRONIZED 동시 2건 자리 2개 over_budget_rate=0.0020
  - SYNCHRONIZED 동시 2건 자리 2개 over_budget_rate=0.0000
  - SYNCHRONIZED 동시 2건 자리 1개 over_budget_rate=0.0000
  - SYNCHRONIZED 동시 10건 자리 6개 over_budget_rate=0.0000
  - REDIS 동시 30건 자리 1개 over_budget_rate=0.0010
  - REDIS 동시 30건 자리 16개 over_budget_rate=0.0000
  - REDIS 동시 10건 자리 1개 over_budget_rate=0.0000
- claim-12: NONE은 동시 요청 30, 충돌율 0.1에서 violations 204, 동시 요청 2, 충돌율 1.0에서 1500, 동시 요청 10, 충돌율 0.5에서 1200, 동시 요청 10, 충돌율 1.0에서 2700, 동시 요청 30, 충돌율 0.5에서 1428, 동시 요청 30, 충돌율 1.0에서 2958을 내어 실격되었다.
  - NONE 동시 30건 자리 28개 violations=204
  - NONE 동시 2건 자리 1개 violations=1500
  - NONE 동시 10건 자리 6개 violations=1200
  - NONE 동시 10건 자리 1개 violations=2700
  - NONE 동시 30건 자리 16개 violations=1428
  - NONE 동시 30건 자리 1개 violations=2958

**권장 (조건부)**
- 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 1.0이고 동시 요청 10 이상: PESSIMISTIC
- 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.5이고 동시 요청 30: PESSIMISTIC
- 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.1 이하이고 동시 요청 2: PESSIMISTIC
- 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.5 이상이고 동시 요청 2: SYNCHRONIZED
- 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.5 이하이고 동시 요청 10: REENTRANT_LOCK
- 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.1 이하이고 동시 요청 30: SYNCHRONIZED
- 한정 조건: contention, conflict_rate, instances, environment
- 근거 주장: claim-01, claim-02, claim-03, claim-04, claim-05, claim-06, claim-07, claim-08, claim-09, claim-10, claim-12
- 치르는 것: PESSIMISTIC을 고른 구역은 모든 요청에 잠금용 DB 왕복을 하나 더 치러 동시 요청 30, 충돌율 0.5에서 p50이 28.655 ms로 SYNCHRONIZED의 25.0882 ms보다 높고, in-JVM 락을 고른 구역은 인스턴스가 하나라는 전제 자체를 치른다.

**일반론과 어긋난 칸.** 일반론: 충돌이 드물면 낙관적 락이 비관적 락보다 빠르다.
- OPTIMISTIC 동시 2건 자리 2개 p50=13.8287
- PESSIMISTIC 동시 2건 자리 2개 p50=6.0099
- OPTIMISTIC 동시 2건 자리 2개 wait_share=0.0000
- OPTIMISTIC 동시 2건 자리 2개 observed_conflict=0.0000
- OPTIMISTIC 동시 2건 자리 2개 failure_rate=0.0000
- OPTIMISTIC 동시 30건 자리 30개 p50=33.8750
- PESSIMISTIC 동시 30건 자리 30개 p50=29.9430
- 이 조건에서 왜 그런가: 이 조건에서 OPTIMISTIC의 wait_share는 0.0이고 observed_conflict도 0.0이며 failure_rate도 0.0이다. 기다린 요청도 없고 실패한 시도도 없으므로 p50 13.8287 ms와 PESSIMISTIC의 6.0099 ms의 차이는 경합이나 재시도에서 나온 것이 아니라 요청마다 고정으로 붙는 작업에서 나온다. 낙관적 락 변형은 version 조회와 조건부 UPDATE를 요청마다 수행하고, 비관적 락 변형은 잠금 조회 왕복 하나를 수행한다. 충돌이 없다는 전제는 낙관적 락이 아낀다고 말하는 대기 시간을 0으로 만들어 버리고, 남는 것은 더해진 작업뿐이다. 동시 요청 30, 충돌율 0.0에서도 같은 방향으로 33.875 ms와 29.943 ms로 벌어진다.
- 일반론이 참이 되는 조건: 이 표 안에는 그 일반론이 참이 되는 측정 조건이 없다. 열두 조합 전부에서 PESSIMISTIC의 p50과 p95가 OPTIMISTIC보다 낮다. 참이 되려면 비관적 락이 쥐는 구간이 길어 다른 요청의 대기가 요청당 추가 작업보다 커지거나, 잠금을 얻는 왕복 자체가 version 확인과 조건부 UPDATE보다 비싼 무대여야 하고, 이 측정은 그런 조건을 포함하지 않는다.

한계:
- 구역별 순위는 1순위 지표인 over_budget_rate가 거의 모든 조건에서 0.0이므로 p95로 정하고, p95 차이가 그 조건의 산포 안에 들어가는 자리에서만 p50으로 갈랐다. 다른 기준을 쓰면 구역 경계가 달라진다.
- SYNCHRONIZED와 REENTRANT_LOCK의 차이는 동시 요청 10의 충돌율 0.5 이하에서 p95로 0.2에서 1.1 ms이고 그 조건들의 p95 산포가 그 폭을 넘는다. 두 전략의 구역 경계는 이 표로 가려지지 않으며, 그 구역의 선택은 산포가 작은 p50에서 나왔다.
- 측정이 단일 JVM에서 이루어졌다. SYNCHRONIZED와 REENTRANT_LOCK의 값은 인스턴스가 하나일 때만 해당하며, 인스턴스가 둘 이상인 환경의 값은 이 표에 없다. 그러므로 위 구역은 인스턴스 1 밖으로 넓어지지 않는다.
- 값은 이 하드웨어와 컨테이너 구성에서 나온 것이므로 절대값을 다른 환경으로 옮길 수 없다. 전략 사이의 상대 순서만 이 환경 안에서 읽을 수 있다.
- 불변식은 추정이다. 활성 신청이 하나를 넘지 않아야 한다는 조건을 업무가 장애로 보는지는 이 측정이 확인하지 않았다.
- 값이 빈 조건은 없고 백분위를 비워 둔 조건도 없으나, 조건마다 반복이 세 번뿐이어서 산포 판정 자체의 표본이 작다.
- 다수의 조건에서 산포가 임계를 넘었고 특히 p99와 max가 그렇다. 그 통계를 인용한 비교는 반복 사이 흔들림 안에 들어갈 수 있다.
- NONE의 observed_conflict는 설계 충돌율이 1.0인 조건에서도 모두 0.0이다. 락이 없는 기준선에서는 충돌이 집계되지 않으므로 관측 충돌율을 전략 사이에 같은 뜻으로 비교할 수 없다.
- 설계 충돌율과 관측 충돌율이 어긋난 조건이 있다. 동시 요청 2, 충돌율 1.0에서 관측값이 0.5이고, SYNCHRONIZED와 REENTRANT_LOCK과 REDIS와 OPTIMISTIC의 동시 요청 2, 충돌율 0.5 조건에서는 0.0이므로 설계대로 충돌이 일어나지 않은 자리가 있다. 충돌율로 나눈 구역 경계도 그만큼 흐리다.
- 지연 예산을 넘긴 조건이 둘뿐이어서 1순위 지표로는 전략을 거의 가릴 수 없다. 순위는 사실상 p95와 p50에서 나왔다.
- 표는 전략마다 쥐는 구간이 다른 상태로 측정되었다. 비관적 락과 낙관적 락은 대상 코드가 잠그는 경로를 가리키고 나머지는 호출 전체를 감싸므로, 같은 조건의 숫자에 변형 경로의 추가 작업이 섞여 있다.
- 도메인 프로필이 없어 어느 구역이 실제 트래픽에 해당하는지 이 측정으로는 고를 수 없다. 구역 하나로 좁히려면 운영의 동시 요청 수와 충돌율이 필요하다.

| 축 | 대상 | 칸 | 근거 |
| --- | --- | --- | --- |
| inference | claim-01 | 3 | 인용한 PESSIMISTIC 30/1.0 p95 45.5171은 같은 조건의 SYNCHRONIZED 53.316, REENTRANT_LOCK 59.8285보다 낮고, 순위 지표인 p95의 이웃 조건도 같은 방향이다. 30/0.5에서 PESSIMISTIC 41.4491 < SYNCHRONIZED 47.5523, 10/1.0에서 24.3456 < 34.2141이다. 다만 이웃 30/0.5의 p50은 PESSIMISTIC 28.655 > SYNCHRONIZED 25.0882로 반대이며 이 자리는 gives_up에서 밝혔다. 이 문장 자체는 순위가 바뀌는 좌표를 지목하지 않는다. |
| inference | claim-02 | 3 | 인용한 10/1.0에서 PESSIMISTIC p95 24.3456과 p50 17.2324는 REENTRANT_LOCK 27.3994, SYNCHRONIZED 34.2141보다 낮고, 같은 충돌율의 이웃 30/1.0도 45.5171 < 53.316으로 같은 방향이다. 이웃 2/1.0의 p95는 PESSIMISTIC 15.9998 > SYNCHRONIZED 15.1139, p50은 11.4347 > REENTRANT_LOCK 10.8803으로 반대이고 이웃 10/0.5의 p95도 27.1145 > 26.7597로 반대지만, 전자는 claim-04가 그 좌표를 적고 후자는 권장이 그 구역을 REENTRANT_LOCK에 넘겨 유리한 자리만 고른 것이 되지 않는다. 이 문장은 바뀌는 좌표를 직접 대지 않는다. |
| inference | claim-03 | 3 | 인용한 30/0.5 p95 41.4491은 REENTRANT_LOCK 46.3188, SYNCHRONIZED 47.5523보다 낮다. 이웃 10/0.5 p95는 PESSIMISTIC 27.1145 > REENTRANT_LOCK 26.7597로 반대이나 두 조건 모두 p95 산포가 임계를 넘어 0.35 ms 차이가 흔들림 안이고, 이웃 30/0.1 p95는 37.4014 > 30.2311로 반대이며 그 자리는 claim-05가 적었다. 같은 조건의 p50은 28.655 > 25.0882로 반대이고 gives_up에 적혀 있다. 이 문장 자체에는 순위가 바뀌는 좌표가 없다. |
| inference | claim-04 | 4 | 충돌율 1.0 줄에서 10/1.0의 PESSIMISTIC p95 24.3456 < SYNCHRONIZED 34.2141가 2/1.0에서 15.9998 > 15.1139, p50 11.4347 > 10.7784로 돌아서는 자리를 동시 요청 2로 집어 말했다. 이웃 2/0.5 p95도 PESSIMISTIC 20.1853 > SYNCHRONIZED 19.8921로 같은 방향이다. 같은 조건의 p99 25.5629 < 29.564와 max 47.1976 < 50.4153은 방향이 반대지만 그 두 통계의 산포 초과는 한계에 적혀 있고 순위 지표는 p95와 p50이다. |
| inference | claim-05 | 4 | 동시 요청 30 줄에서 충돌율 0.5의 p95 41.4491 < 47.5523가 충돌율 0.1에서 37.4014 > SYNCHRONIZED 30.2311, REENTRANT_LOCK 31.858, REDIS 33.5452로 돌아서는 자리를 충돌율로 지목했다. 이웃 30/0.0 p95도 PESSIMISTIC 35.6741 > REDIS 35.2091로 같은 방향이다. 이웃 10/0.1에서는 26.9032 < REDIS 33.7111이지만 같은 조건의 REENTRANT_LOCK 26.2253, SYNCHRONIZED 26.433보다 높아 그 구역에서도 1위가 아니고, 권장은 그 구역을 PESSIMISTIC에 주지 않는다. |
| inference | claim-06 | 3 | 2/0.0의 p50 6.0099와 2/0.1의 11.7234는 같은 조건 REENTRANT_LOCK 11.7994, 11.9494와 SYNCHRONIZED 12.2258, 13.9673보다 낮다. 이웃 2/0.5 p50은 PESSIMISTIC 13.2526 > SYNCHRONIZED 11.7233, REENTRANT_LOCK 11.9348로 반대이지만 권장 구역이 충돌율 0.1 이하로 끊겨 그 자리를 포함하지 않는다. 2/0.1의 min_round 8.8407이 REENTRANT_LOCK 43.9117보다 낮고 관측 충돌율이 0.0이라는 점은 다른 지표의 한정이며 문장은 p50만 말한다. 바뀌는 좌표를 값으로 대지는 않았다. |
| inference | claim-07 | 3 | 10/0.0, 10/0.1, 10/0.5의 p50은 REENTRANT_LOCK 19.8146, 19.8998, 18.6233로 SYNCHRONIZED 20.1091, 20.0694, 18.8286보다 낮고 세 조건 모두 p50 산포가 임계를 넘지 않았다. 이웃 30/0.0, 30/0.1, 30/0.5의 p50은 SYNCHRONIZED 25.161, 23.8365, 25.0882 < REENTRANT_LOCK 26.1687, 26.7027, 25.8804로, 이웃 2/0.5도 11.7233 < 11.9348로 반대지만 동시 요청 30의 역전은 claim-08이 값으로 적었다. 이 문장 자체는 뒤집히는 좌표를 대지 않는다. |
| inference | claim-08 | 3 | 30/0.0과 30/0.1에서 SYNCHRONIZED p50 25.161, 23.8365와 p95 31.8026, 30.2311이 REENTRANT_LOCK 26.1687, 26.7027과 34.9881, 31.858보다 낮다. 이웃 10/0.0, 10/0.1의 p50은 REENTRANT_LOCK 19.8146, 19.8998 < SYNCHRONIZED 20.1091, 20.0694이고 10/0.1 p95도 26.2253 < 26.433, 이웃 30/0.5 p95도 46.3188 < 47.5523로 반대다. 동시 요청 10의 역전은 claim-07이 적고 30/0.5는 권장에서 PESSIMISTIC 구역이라 유리한 자리만 고른 것이 되지 않으나, 문장 안에 바뀌는 좌표는 없다. |
| inference | claim-09 | 4 | 2/1.0, 10/0.5, 30/0.1의 failure_rate 0.0과 10/1.0의 0.5, 30/0.5의 0.3333, 30/1.0의 0.833을 나란히 적어 요청 손실이 시작되는 좌표를 동시 요청 10의 충돌율 1.0과 동시 요청 30의 충돌율 0.5로 집었다. 이웃으로 본 10/0.5의 failure_rate도 0.0으로 같은 방향이고, 같은 조건의 wait_max 319.0941과 30/0.5의 124.0353은 손실이 0인 자리에도 재시도 대기가 남는다는 한정이지 반대 방향이 아니다. 2/1.0과 30/0.1의 관측 충돌율 0.5, 0.0667이 설계값과 어긋난 점은 한계에 적혀 있다. |
| inference | claim-10 | 3 | 10/1.0과 30/1.0에서 PESSIMISTIC, SYNCHRONIZED, REENTRANT_LOCK, REDIS의 failure_rate는 모두 0.0으로 인용과 맞고 이 지표에는 뒤집히는 이웃이 없다. 다만 REDIS 30/1.0의 over_budget_rate 0.001과 max 201.0748, wait_max 204.0292, 10/1.0의 wait_max 205.8774는 요청을 잃지 않는 대신 예산을 넘긴 자리가 있음을 보여 주는데 그 값은 claim-11이 따로 적었다. |
| inference | claim-11 | 3 | SYNCHRONIZED 2/0.5의 over_budget_rate 0.002와 REDIS 30/1.0의 0.001 외에 인용한 이웃 2/0.1, 2/1.0, 10/0.5, 30/0.5, 10/1.0은 모두 0.0으로 같은 방향이다. 다만 OPTIMISTIC 30/1.0은 wait_max 299.5596으로 예산 200을 넘겼는데도 over_budget_rate가 0.0이고 failure_rate가 0.833이어서, 탈락한 요청은 이 지표에 들어오지 않는다. SYNCHRONIZED 2/0.5의 max 437.6082와 min_round 0.9857은 산포 450%를 넘긴 단발 지연이라 0.002의 무게도 그만큼이다. |
| inference | claim-12 | 3 | NONE은 30/0.1에서 violations 204, 2/1.0에서 1500, 10/0.5에서 1200, 10/1.0에서 2700, 30/0.5에서 1428, 30/1.0에서 2958로 인용과 맞고 disqualified 목록에도 NONE이 있다. 이웃 2/0.5, 2/0.1, 10/0.1, 30/0.0의 violations는 0이지만 한 조건의 위반으로 실격이 정해지므로 반대 방향이 아니다. 같은 조건들의 관측 충돌율이 모두 0.0이라 위반이 어느 충돌에서 나왔는지는 이 표로 갈 수 없고 그 점은 한계에 적혀 있다. |
| scope | — | 4 | 여섯 구역의 when 문장이 모두 동시 요청 수와 충돌율을 값으로 끊고, 같은 문장 안에서 "인스턴스가 하나이고"로 단일 JVM 전제를 달고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있고 Hikari 풀이 40인 구성을 들어 "이 구성에서"로 범위를 묶는다. 예로 충돌율 1.0이고 동시 요청 10 이상 구역의 PESSIMISTIC 권장은 네 조건이 모두 문장에 들어가 있다. conditions 에 적힌 contention, conflict_rate, instances, environment 가운데 권장 문장에 반영되지 않고 목록에만 남은 것은 없다. |
| divergence | — | 4 | 지목한 2/0.0에서 OPTIMISTIC p50 13.8287이 PESSIMISTIC 6.0099보다 높아 충돌이 드물 때 낙관적 락이 빠르다는 일반론과 반대 방향이다. 과정을 같은 조건의 wait_share 0.0, observed_conflict 0.0, failure_rate 0.0에 걸어, 기다린 요청과 실패한 시도가 없으므로 차이가 경합이나 재시도가 아니라 요청마다 고정으로 붙는 작업에서 나온다고 밝히고 30/0.0의 33.875와 29.943으로 같은 방향을 확인한다. 더해 일반론이 참이 되려면 비관적 락이 쥐는 구간이 길어 대기가 요청당 추가 작업보다 커지거나 잠금 왕복이 version 확인과 조건부 UPDATE보다 비싼 무대여야 한다고 이 측정 밖을 지목했고, 열두 조합 모두 PESSIMISTIC의 p50과 p95가 더 낮다는 서술도 표와 맞다. |

반론이 지목한 반대 칸:
- claim-01: PESSIMISTIC 동시 30건 자리 16개 p50; SYNCHRONIZED 동시 30건 자리 16개 p50; REENTRANT_LOCK 동시 30건 자리 16개 p50; PESSIMISTIC 동시 30건 자리 1개 p50; SYNCHRONIZED 동시 30건 자리 1개 p50
- claim-02: PESSIMISTIC 동시 10건 자리 6개 p95; REENTRANT_LOCK 동시 10건 자리 6개 p95; PESSIMISTIC 동시 10건 자리 6개 p50; REENTRANT_LOCK 동시 10건 자리 6개 p50; SYNCHRONIZED 동시 10건 자리 6개 p50; PESSIMISTIC 동시 2건 자리 1개 p95; SYNCHRONIZED 동시 2건 자리 1개 p95; PESSIMISTIC 동시 2건 자리 1개 p50; REENTRANT_LOCK 동시 2건 자리 1개 p50
- claim-03: PESSIMISTIC 동시 10건 자리 6개 p95; REENTRANT_LOCK 동시 10건 자리 6개 p95; PESSIMISTIC 동시 30건 자리 16개 p50; SYNCHRONIZED 동시 30건 자리 16개 p50; REENTRANT_LOCK 동시 30건 자리 16개 p50; PESSIMISTIC 동시 30건 자리 28개 p95; SYNCHRONIZED 동시 30건 자리 28개 p95
- claim-04: PESSIMISTIC 동시 2건 자리 1개 p99; SYNCHRONIZED 동시 2건 자리 1개 p99; PESSIMISTIC 동시 2건 자리 1개 max; SYNCHRONIZED 동시 2건 자리 1개 max; SYNCHRONIZED 동시 2건 자리 1개 observed_conflict; PESSIMISTIC 동시 2건 자리 1개 observed_conflict; SYNCHRONIZED 동시 2건 자리 2개 throughput_min
- claim-05: PESSIMISTIC 동시 10건 자리 10개 p95; REDIS 동시 10건 자리 10개 p95; PESSIMISTIC 동시 30건 자리 30개 p95; REDIS 동시 30건 자리 30개 p95; PESSIMISTIC 동시 30건 자리 28개 observed_conflict
- claim-06: PESSIMISTIC 동시 2건 자리 2개 p50; SYNCHRONIZED 동시 2건 자리 2개 p50; REENTRANT_LOCK 동시 2건 자리 2개 p50; PESSIMISTIC 동시 2건 자리 2개 p50; PESSIMISTIC 동시 2건 자리 2개 p50; PESSIMISTIC 동시 2건 자리 2개 observed_conflict; PESSIMISTIC 동시 2건 자리 2개 throughput_min; REENTRANT_LOCK 동시 2건 자리 2개 throughput_min
- claim-07: SYNCHRONIZED 동시 30건 자리 30개 p50; REENTRANT_LOCK 동시 30건 자리 30개 p50; SYNCHRONIZED 동시 30건 자리 28개 p50; REENTRANT_LOCK 동시 30건 자리 28개 p50; SYNCHRONIZED 동시 30건 자리 16개 p50; REENTRANT_LOCK 동시 30건 자리 16개 p50; SYNCHRONIZED 동시 2건 자리 2개 p50; REENTRANT_LOCK 동시 2건 자리 2개 p50
- claim-08: REENTRANT_LOCK 동시 10건 자리 10개 p50; SYNCHRONIZED 동시 10건 자리 10개 p50; REENTRANT_LOCK 동시 10건 자리 10개 p50; SYNCHRONIZED 동시 10건 자리 10개 p50; REENTRANT_LOCK 동시 10건 자리 10개 p95; SYNCHRONIZED 동시 10건 자리 10개 p95; REENTRANT_LOCK 동시 30건 자리 16개 p95; SYNCHRONIZED 동시 30건 자리 16개 p95
- claim-09: OPTIMISTIC 동시 2건 자리 1개 observed_conflict; OPTIMISTIC 동시 30건 자리 28개 observed_conflict; OPTIMISTIC 동시 10건 자리 6개 wait_max; OPTIMISTIC 동시 10건 자리 6개 failure_rate; OPTIMISTIC 동시 30건 자리 16개 wait_max; OPTIMISTIC 동시 30건 자리 16개 failure_rate
- claim-10: REDIS 동시 30건 자리 1개 over_budget_rate; REDIS 동시 30건 자리 1개 max; REDIS 동시 30건 자리 1개 wait_max; REDIS 동시 10건 자리 1개 wait_max; REDIS 동시 10건 자리 1개 over_budget_rate
- claim-11: SYNCHRONIZED 동시 2건 자리 2개 max; SYNCHRONIZED 동시 2건 자리 2개 p99; SYNCHRONIZED 동시 2건 자리 2개 throughput_min; SYNCHRONIZED 동시 2건 자리 2개 max; SYNCHRONIZED 동시 2건 자리 1개 max; OPTIMISTIC 동시 30건 자리 1개 wait_max; OPTIMISTIC 동시 30건 자리 1개 over_budget_rate; OPTIMISTIC 동시 30건 자리 1개 failure_rate
- claim-12: NONE 동시 2건 자리 2개 violations; NONE 동시 2건 자리 2개 observed_conflict; NONE 동시 10건 자리 10개 violations; NONE 동시 10건 자리 10개 observed_conflict; NONE 동시 30건 자리 30개 violations; NONE 동시 2건 자리 2개 violations; NONE 동시 2건 자리 2개 p50

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-01 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-01 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트의 같은 날짜, 같은 시간대에 대해 가지는 활성 알림 신청은 하나를 넘지 않는다. 같은 조건의 신청 요청이 여러 번 들어와도 남는 활성 신청은 같은 하나이며, 요청자는 그 하나를 돌려받는다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:16-17`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:16-16`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34` |  |
| cand-01 | 양쪽 빨간불 | 측정 | sequential=PASS, breaks_at_full_conflict=PASS, holds_at_zero_conflict=PASS, variant=PASS, variant=PASS | `cand-01.gates.i1.json` |  |
| cand-01 | 실격 전략 | 측정 | NONE | `cand-01.scorecard.json` |  |
| cand-01 | 권장이 칸에서 따라 나오는가 | 추정 | 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 1.0이고 동시 요청 10 이상: PESSIMISTIC; 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.5이고 동시 요청 30: PESSIMISTIC; 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.1 이하이고 동시 요청 2: PESSIMISTIC; 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.5 이상이고 동시 요청 2: SYNCHRONIZED; 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.5 이하이고 동시 요청 10: REENTRANT_LOCK; 인스턴스가 하나이고, MySQL 8.4.8의 REPEATABLE-READ와 Redis 7.4가 CPU 20개 한 호스트에 함께 있으며 Hikari 풀이 40인 이 구성에서, 충돌율 0.1 이하이고 동시 요청 30: SYNCHRONIZED | claim-01, claim-02, claim-03, claim-04, claim-05, claim-06, claim-07, claim-08, claim-09, claim-10, claim-12 |  |
| cand-01 | 어긋남의 메커니즘 | 추정 | 이 조건에서 OPTIMISTIC의 wait_share는 0.0이고 observed_conflict도 0.0이며 failure_rate도 0.0이다. 기다린 요청도 없고 실패한 시도도 없으므로 p50 13.8287 ms와 PESSIMISTIC의 6.0099 ms의 차이는 경합이나 재시도에서 나온 것이 아니라 요청마다 고정으로 붙는 작업에서 나온다. 낙관적 락 | OPTIMISTIC 동시 2건 자리 2개 p50=13.8287; PESSIMISTIC 동시 2건 자리 2개 p50=6.0099; OPTIMISTIC 동시 2건 자리 2개 wait_share=0.0000; OPTIMISTIC 동시 2건 자리 2개 observed_conflict=0.0000; OPTIMISTIC 동시 2건 자리 2개 failure_rate=0.0000; OPTIMISTIC 동시 30건 자리 30개 p50=33.8750; PESSIMISTIC 동시 30건 자리 30개 p50=29.9430 |  |

