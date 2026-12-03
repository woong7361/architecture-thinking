# 락 벤치마크 리포트 — run `alert-kata-04`

> 이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. 측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.

## run 요약

- 대상: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\phase2\taskF\alert-kata`
- 사본: `C:\Users\PC-220627-03\Desktop\project\task\architecture-thinking\.codex\skills\lock-benchmark-agent\runs\alert-kata-04\workspace`
- 추출기가 대상에서 찾은 전략: OPTIMISTIC, PESSIMISTIC. 이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.
- 발견 세션 3개. 후보 1개가 들어가고 13개가 상한에 잘렸다.
- 픽스처 상태: FIXTURE_FAILED 1
- 스코어카드 0개, 빈 칸 0개
- 상한에 걸린 자리: cand-01 FIXTURE_FAILED (refine_cap)
- 이 run 에서 탈락시킨 규칙: 없음
- 탈락시킨 적 없는 규칙 (공허 후보): 23개. 여러 run 을 모아 다시 본다.

## 후보

### cand-01 — `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch`

#### 발견

- 좌표: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java` `dispatch` 15-21행
- 종류: existing_lock, 일치 2, 세션 [1, 2]
- 자원: AlertLockKey.of(subscription)과 AvailabilityLockKey.of(subscription.courtId(), subscription.playDate())가 만든 두 Redis 락 키
- 왜 깨지는가: 신청락과 빈자리락 두 개를 한 구간에서 잡아야 하므로 반대 순서로 잡는 다른 경로와 동시에 들어오면 서로의 락을 기다리게 된다.
- 왜 깨지는가: 두 요청이 같은 두 키를 서로 다른 순서로 집으면 서로의 두 번째 락을 기다려 양쪽이 예산을 다 쓰고 실패한다.
- 근거 `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-20`

```
        LockRequest alert = LockRequest.alert(subscription);
        LockRequest availability =
                LockRequest.availability(subscription.courtId(), subscription.playDate());

        return facade.inOrder(List.of(alert, availability), session -> steps.afterBothLocked());
```

#### 픽스처

- 상태: **FIXTURE_FAILED** (iteration 3)
- 불변식 (추정. 사람이 대조할 것): 한 사용자가 같은 코트와 경기일과 시간대에 대해 가진 활성 신청은 많아야 하나다.
- 확인 방법: status 가 WATCHING 인 행을 user_id, court_id, play_date, time_slot 으로 묶어 건수가 1을 넘는 묶음만 남기고, 그 묶음 수를 위반 건수로 돌려준다.
- 락 키: user_id, court_id, play_date, time_slot. 불변식의 식별 열 넷이고 key(request) 가 이 넷을 이어 붙인 값을 돌려주므로 비교군 락의 범위는 불변식의 범위와 같다. 대상이 쥐는 두 락과 두 변형의 직렬화 범위는 이보다 넓다. 신청락은 court_id, play_date, time_slot 으로만 잡혀 같은 코트와 경기일과 시간대를 보는 다른 사용자의 신청까지 직렬화하고, 빈자리락은 court_id 와 play_date 로만 잡혀 같은 코트와 경기일의 다른 시간대까지 직렬화하며, 두 변형은 kata_users 의 사용자 행으로 잡혀 같은 사용자의 다른 코트와 경기일과 시간대까지 직렬화한다. 세 범위 모두 불변식의 식별 열을 포함하므로 위반을 놓치지는 않는다. request 가 네 열을 keyIndex 로 함께 움직이므로 회차 안에서 이 넓은 범위에 걸려 직렬화되는 무관 요청은 생기지 않는다.. keyIndex 가 바꾸는 열: user_id, court_id, play_date, time_slot. lock_key 의 식별 열 넷과 같다. request(keyIndex, seq) 가 네 열을 모두 keyIndex 로 움직이고 seq 는 어느 열에도 들어가지 않으므로, keyIndex 가 같으면 같은 신청 행과 같은 두 락 키를 가리키고 다르면 네 열이 모두 달라져 행과 락 키가 서로 겹치지 않는다. 네 열이 불변식의 식별 열이라는 것은 AlertRepository.findActive 의 where 절에서 확인되고, 그중 셋이 대상의 신청락 키를 이루고 둘이 빈자리락 키를 이룬다는 것은 AlertLockKey.of 와 AvailabilityLockKey.of 에서 확인된다.
- 근거: `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-20`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:7-8`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-16`
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:16-31`: 같은 식별 열 넷과 status 로 활성 신청을 읽는 조회다. 대상 dispatch 는 두 락을 쥔 구간의 작업을 LockPathSteps 로 호출자에게 넘기므로 구간 안에 데이터 접근 코드가 없고, 픽스처가 그 구간을 채우며 같은 다섯 열로 직접 센다. 이 메서드를 부르는 곳은 AlertService 와 두 변형뿐이므로 invoke 경로에 들어오지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:56-59`: 활성 신청 행을 새로 남기는 저장이다. 픽스처의 구간 작업이 같은 다섯 열을 INSERT 로 직접 넣으므로 invoke 는 이 메서드를 부르지 않는다. 부르는 곳은 조회가 비었을 때의 AlertService 와 두 변형뿐이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:17-19`: 사용자 행을 잠근 뒤 같은 식별 열로 조회하고 없으면 남기는 변형의 본문이다. PESSIMISTIC 변형 선언이 부르는 자리이고 발송 경로에는 이 호출이 없으므로 invoke 경로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:21-23`: 사용자 행의 버전을 올린 뒤 같은 식별 열로 조회하고 없으면 남기는 변형의 본문이다. OPTIMISTIC 변형 선언이 부르는 자리이고 발송 경로에는 이 호출이 없으므로 invoke 경로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticAlertService.java:37-63`: OPTIMISTIC 변형의 재시도 루프다. 픽스처는 VariantSpec.retrying 으로 부를 것과 충돌 예외와 시도 상한만 선언하고 재시도는 하네스가 하므로 이 루프 자체는 회차에 들어오지 않는다. 선언한 상한 5는 이 서비스의 기본 정책과 같은 값이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:34-34`: kata_users 의 사용자 행에 쓰기 잠금을 거는 자리다. PESSIMISTIC 변형만 이 경로로 들어오고 발송 경로는 사용자 행을 잠그지 않으므로 invoke 경로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:38-38`: 사용자 행의 버전을 읽는 자리다. OPTIMISTIC 변형이 충돌을 판정하는 데만 쓰고 발송 경로는 버전을 보지 않으므로 invoke 경로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:44-54`: kata_users 의 버전을 기대값과 견주어 올리는 비교 수정이고, 한 행도 바꾸지 못하면 OPTIMISTIC 변형이 충돌로 판정하는 근거가 된다. 이 자리는 신청 행이 아니라 사용자 행만 건드리며 OptimisticSubscriptionAttempt 를 거쳐야 닿는다. 발송 경로는 사용자 행을 읽지도 쓰지도 않으므로 invoke 경로 밖이고, 픽스처는 이 비교 수정을 VariantSpec.retrying 이 부르는 변형 안에서만 거친다. reset 이 모든 키 몫의 사용자 행을 version 0 으로 넣어 이 비교 수정의 선행 데이터를 준비한다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertRepository.java:57-57`: 신청 행을 영속화하는 호출이다. invoke 가 이 메서드를 부르지 않으므로 이 줄도 경로 밖이다. 이 호출은 트랜잭션을 요구하고 픽스처의 구간 작업은 JdbcTemplate 으로 트랜잭션 밖에서 행을 넣는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:15-15`: 변형의 독립 트랜잭션 경계다. OPTIMISTIC 변형 선언이 이 메서드를 부를 때만 열리고, invoke 는 트랜잭션을 열지 않고 구간 작업을 수행하므로 경로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-14`: 변형의 트랜잭션 경계다. 행 잠금이 이 경계 안에서만 유지되며 PESSIMISTIC 변형 선언이 이 메서드를 부를 때만 열리므로 invoke 경로 밖이다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AvailabilityRefreshService.java:16-27`: 같은 두 락 키를 반대 순서로 집고 작업 도중 escalate 로 신청락을 올리는 갱신 경로다. 픽스처의 invoke 는 발송 경로만 부르므로 이 경로는 회차에 들어오지 않는다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/AlertService.java:14-19`: 같은 식별 열의 신청 행을 조회 후 생성으로 쓰는 자리이며 저장소의 조회와 저장을 부르는 세 곳 가운데 하나다. 발송 경로가 부르지 않고 DistributedAlertService 가 자기 락 구간에서 부른다.
- 범위 밖 `src/main/java/com/thinking/tennis/kata/DistributedAlertService.java:22-54`: 같은 신청락 키 하나만 쥐고 같은 신청 행을 쓰는 별도 경로다. 두 락을 쥐는 구간이 아니므로 이 후보의 invoke 경로 밖이다.

정제 이력:
- iteration 1 fixture_gen PASS: 위반 없음
- iteration 2 fixture_refine PASS: 위반 없음
- iteration 3 fixture_refine PASS: 위반 없음

#### 스코어카드

격자가 돌지 않았다.

#### 해석

해석 단계가 돌지 않았다.

## 판정 시트

측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. 기각이 한 건도 없으면 이 기록은 "AI가 맞다고 한다"를 한 겹 포장한 것이다.

| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |
| --- | --- | --- | --- | --- | --- |
| cand-01 | 후보 좌표 | 측정 | 일치 2/3 | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:15-21` |  |
| cand-01 | 불변식이 업무 규칙인가 | 추정 | 한 사용자가 같은 코트와 경기일과 시간대에 대해 가진 활성 신청은 많아야 하나다. | `src/main/java/com/thinking/tennis/kata/AlertDispatchService.java:16-20`, `src/main/java/com/thinking/tennis/kata/AlertRepository.java:19-21`, `src/main/java/com/thinking/tennis/kata/AlertLockKey.java:7-8`, `src/main/java/com/thinking/tennis/kata/OptimisticSubscriptionAttempt.java:17-19`, `src/main/java/com/thinking/tennis/kata/PessimisticAlertService.java:14-16` |  |
| cand-01 | 양쪽 빨간불 | 측정 | FIXTURE_FAILED | `cand-01.gates.i3.json` |  |

