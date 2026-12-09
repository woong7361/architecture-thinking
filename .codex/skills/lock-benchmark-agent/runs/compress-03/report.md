# 락 벤치마크 리포트 — run `compress-03`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\compress-03\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개가 서로 다른 자리 6개를 냈다.
- 압축: 자리 6개 가운데 묶음 1개, 폐기 2개, 채점 탈락 0개. 측정까지 간 후보 1개, 상한에 밀린 후보 0개.
- 픽스처 상태: READY 1
- 스코어카드 0개, 빈 칸 0개
- 상한에 걸린 자리: ? TOOLCHAIN_MISMATCH (jdk 17 < [('bench-core', 25)])
- 이 run 에서 탈락시킨 규칙: ['unmeasured']
- 탈락시킨 적 없는 규칙 (공허 후보): 39개. 여러 run 을 모아 다시 본다.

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

- 상태: **READY** (iteration 2)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트의 같은 날짜 같은 시간대를 지켜보는 활성 알림 신청은 요청이 모두 끝난 뒤 한 건만 남는다. 같은 조건으로 활성 신청이 두 건 이상 남으면 빈자리가 생길 때 같은 사람에게 같은 알림이 여러 번 발송된다.
- 확인 방법: status가 'WATCHING'인 행을 user_id, court_id, play_date, time_slot으로 묶어 COUNT(*)가 1보다 큰 묶음을 가져오고, 묶음마다 초과 행 수를 더해 위반 건수로 돌려준다. 종료 상태 행은 WHERE 절에서 빠지므로 세지 않는다.
- 락 키: user_id, court_id, play_date, time_slot. keyIndex 가 바꾸는 열: user_id. court_id와 play_date와 time_slot은 고정이다
- 근거: `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: 같은 활성 행 집합에 닿는 재시도 루프다. 픽스처는 이 루프를 지나지 않고 그 안쪽 한 번의 시도를 직접 부르며 재시도와 충돌 셈은 하네스가 맡는다. 따라서 이 자리의 대기 정책과 예산 소진 판정은 어느 전략의 숫자에도 들어오지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-15`: 낙관적 변형이 같은 행 집합을 건드리기 전에 새 트랜잭션을 여는 자리다. invoke가 부르는 경로가 아니라 OPTIMISTIC 변형만 지나므로, 어댑터가 감싸는 네 전략의 숫자에는 이 트랜잭션 경계가 들어오지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:38-38`: 낙관적 변형이 비교할 version을 읽는 왕복이다. invoke가 부르는 경로가 아니라 OPTIMISTIC 변형만 지나며, 이 조회는 alert_subscriptions 행을 읽지 않고 kata_users 행만 읽는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-14`: 비관적 변형이 같은 행 집합을 조회하고 저장하기 전에 트랜잭션을 여는 자리다. invoke가 부르는 경로가 아니라 PESSIMISTIC 변형만 지나므로 어댑터가 감싸는 네 전략의 숫자에는 들어오지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34`: 비관적 변형이 kata_users 행을 쓰기 잠금으로 잡는 왕복이다. invoke가 부르는 경로가 아니라 PESSIMISTIC 변형만 지나고, 잠그는 열이 user_id 하나이므로 불변식의 식별 열 넷보다 넓게 직렬화한다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 활성 행 집합을 Redis 스핀 락으로 감싸 쓰는 경로다. 픽스처는 AlertService 프록시만 부르므로 이 경로는 측정되지 않고, 이 경로의 락 키에는 user_id가 없어 불변식의 식별 열과 다르다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21`: 신청에서 만든 알림 락과 빈자리 락을 함께 잡는 경로다. 행을 읽거나 쓰지 않고 측정 경로는 그 두 락을 잡지 않으므로 이 숫자에 들어오지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 빈자리 락을 먼저 잡고 알림 락을 작업 도중에 더해 발송 경로와 순서가 반대다. 두 락 모두 측정 경로가 잡지 않으므로 그 역순의 위험은 이 숫자에 나타나지 않는다.
- 범위 밖 `src/test/java/com/thinking/tennis/kata/AlertSubscriptionTest.java:126-133`: 같은 조건의 행을 종료 상태로 바꾸는 유일한 자리다. 픽스처는 활성 신청만 만들고 상태를 바꾸지 않으므로 측정 중에는 종료 행이 생기지 않는다.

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
- iteration 1 fixture_gen UNMEASURED: unmeasured×1
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음

| 축 | 칸 | 근거 |
| --- | --- | --- |
| boundary | 4 | 접근 지점 일곱 개가 모두 설명된다. AlertService.java:14의 @Transactional과 AlertRepository.java:57의 entityManager.persist(subscription)는 invoke가 부르는 service.subscribe(request) 경로 안이고, AlertRepository.java:16-31의 findActive도 같은 경로가 지난다. critique가 찾은 PessimisticAlertService.java:17-18(repository.findActive/orElseGet(save))과 OptimisticSubscriptionAttempt.java:21-22은 variant_sources가 PESSIMISTIC의 calls를 PessimisticAlertService.subscribe로, OPTIMISTIC의 calls를 OptimisticSubscriptionAttempt.subscribe로 지목하고 픽스처 variant(Strategy)가 pessimistic::subscribe와 optimisticAttempt::subscribe를 돌려주므로 측정되는 경로 안에 있다. 나머지 AlertRepository.java:34, AlertRepository.java:38, OptimisticSubscriptionAttempt.java:15는 out_of_scope에 이유와 함께 올라와 있고, 34는 kata_users 행만 쓰기 잠금으로 잡는 왕복, 38은 version만 읽는 조회라는 설명이 코드와 맞는다. |
| key_scope | 4 | lock_key가 'user_id, court_id, play_date, time_slot'이고 invariant_check가 묶는 열도 user_id, court_id, play_date, time_slot이다. 픽스처 check()의 GROUP BY user_id, court_id, play_date, time_slot ... HAVING COUNT(*) > 1이 그 넷을 그대로 쓰고, key(request)가 request.userId() + "|" + request.courtId() + "|" + request.playDate() + "|" + request.timeSlot()을 돌려주므로 키가 세우는 범위와 불변식이 지키는 범위가 같다. 명세의 key_index_changes가 'user_id. court_id와 play_date와 time_slot은 고정이다'라고 적었고, request(int keyIndex, int seq)가 new SubscribeCommand(FIRST_USER_ID + keyIndex, COURT_ID, PLAY_DATE, TIME_SLOT)로 user_id만 keyIndex에 따라 바꾸고 나머지 셋은 상수 필드라는 것이 코드에서 확인된다. |
| section_shape | 4 | held_work가 어댑터 전략은 invoke 전체, 즉 AlertService.subscribe:14-19의 트랜잭션 시작과 조회와 삽입과 커밋이라고 적었고 코드가 그 모양이다. 두 변형의 구간도 PessimisticAlertService.java:16의 lockUserForUpdate 이후부터 커밋까지, AlertRepository.java:44-53의 version 갱신 성공 이후부터 커밋까지로 코드와 맞는다. beyond_invariant가 '두 변형은 불변식의 식별 열 가운데 user_id 하나로만 직렬화하므로 같은 사용자의 다른 코트나 날짜나 시간대 요청까지 함께 기다리게 한다'로 불변식에 필요하지 않은 넓이를 갈라 두었다. acquisitions에 AlertRepository.java:34와 44-53과 57 셋이 경로별 순서(두 변형에서 kata_users 다음 두 번째, 어댑터 전략에서는 유일한 DB 잠금)와 함께 올라와 있고, findActive의 select는 잠금을 얻지 않아 빠진 것이 맞다. 두 변형이 kata_users 잠금 뒤에 alert_subscriptions 잠금을 얻는 같은 순서뿐이므로 reversed_order_paths가 빈 배열이다. AlertDispatchService.java:20의 List.of(alert, availability)와 AvailabilityRefreshService.java:21-23의 availability 먼저 뒤 escalate(alert)는 서로 역순이지만 acquisitions의 행 잠금이 아니라 OrderedLockFacade 락이고 측정 경로가 잡지 않는다. |
| equivalence | 4 | PESSIMISTIC의 extra_work가 'kata_users 행을 PESSIMISTIC_WRITE로 잡는 왕복이 invoke보다 하나 많다'로 횟수를 적었고, PessimisticAlertService.java:16의 repository.lockUserForUpdate(command.userId()) 하나가 AlertService.subscribe보다 더 있는 것이 맞으며 그 뒤 17-18은 invoke와 같은 findActive/save다. OPTIMISTIC의 extra_work도 'version을 읽는 조회와 version을 올리는 갱신 왕복이 invoke보다 둘 많고, 새 트랜잭션을 따로 연다'로 적었고, OptimisticSubscriptionAttempt.java:15의 Propagation.REQUIRES_NEW와 17-18의 currentUserVersion/advanceUserVersion 둘이 코드에 있다. 버린 시도의 작업이 다시 수행된다는 것도 적혀 있어 '없음'으로 눙친 자리가 없다. 두 항목 모두 extra_work_metric으로 '지연 분포 전체와 처리량'을 지목하고, 낙관적 쪽은 재시도한 요청의 지연에 버린 왕복이 들어간다고 어디에 섞이는지까지 적었다. |

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-02 | 후보 좌표 | 측정 | 일치 3/3 | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19` |  |
| cand-02 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트의 같은 날짜 같은 시간대를 지켜보는 활성 알림 신청은 요청이 모두 끝난 뒤 한 건만 남는다. 같은 조건으로 활성 신청이 두 건 이상 남으면 빈자리가 생길 때 같은 사람에게 같은 알림이 여러 번 발송된다. | `src/main/java/com/thinking/tennis/kata/AlertService.java:14-14`, `src/main/java/com/thinking/tennis/kata/AlertService.java:16-18`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19` |  |
| cand-02 | 양쪽 빨간불 | 측정 | sequential=PASS, breaks_at_full_conflict=PASS, holds_at_zero_conflict=PASS, variant=PASS, variant=PASS | `cand-02.gates.i2.json` |  |

