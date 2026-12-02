# 실현 가능성 검토

[설계](plan.md)의 단계마다 "이 저장소의 실제 코드와 실측 기록으로 그 단계가 성립하는가"를 확인한 기록이다. 검토일은 2026-12-02이고, Docker가 꺼져 있어 새 측정은 돌리지 않았다. 아래 숫자는 전부 `phase2/taskF/alert-kata/evidence/`에 있는 기존 실측값이거나 이번에 돌린 결정적 추출기의 출력이다.

판정은 셋으로 적는다. **확인**은 실제 데이터로 성립을 봤다는 뜻이고, **추정**은 성립할 근거는 있으나 실행으로 보지 않았다는 뜻이고, **수정**은 검토 중에 설계를 고쳤다는 뜻이다.

## 요약

| 단계 | 판정 | 근거 |
| --- | --- | --- |
| 1 발견, 규칙 부분 | 확인 | 추출기가 `alert-kata`에서 25개 지점을 열었다 |
| 1 발견, 모델 부분 | 추정 | 조회 후 저장 자리를 규칙이 못 잡는 것은 확인했고, 모델이 잡는지는 돌리지 않았다 |
| 2 양쪽 빨간불 | 확인 | 충돌율 100%에서 100/100 중복, 0%에서 0/100 중복 |
| 2 픽스처 인터페이스 | 확인 | 기존 테스트의 요청 생성과 불변식 쿼리가 인터페이스 다섯 메서드에 1:1로 대응한다 |
| 3 어댑터 | 확인, 수정 | 다섯 중 셋이 있고 둘은 없다. 기존 Redis 서비스는 키가 박혀 있어 재사용 범위를 줄였다 |
| 4 지표 | 확인, 수정 | 낙관적·Redis는 신호가 있고, 비관적은 없어 DB 상태값으로 바꿨다. `synchronized`는 시간으로만 잰다 |
| 4 경합 축 | 확인 | 경합 2·10·30에서 충돌율 0.33·0.82·0.94 |
| 4 실행 시간 | 추정, 수정 | 조건당 15초 안팎. 60칸 3회면 45분 안팎이라 작업 시간 축을 기본에서 뺐다 |
| 5 재현 목표 칸 | 확인 | 충돌율 100%, 경합 2에서 비관적 11.8ms, 낙관적 15.6ms |
| 오케스트레이션 재사용 | 확인 | 2-2 runner의 클라이언트, 검증기, 인용 게이트가 도메인 중립으로 분리돼 있다 |
| 라이브 실행 | 미수행 | Docker 데몬이 꺼져 있다. JDK 25.0.4.1과 Maven 3.9.12는 있다 |

## 단계 1. 발견

규칙 추출기 `.codex/skills/source-evidence-agent/pipeline/tools/list_sites.py`를 그대로 돌렸다. 결과는 지점 25개, 규칙 9개다.

```
   6  entity_manager_op
   5  transactional
   3  propagation_value
   3  retry_budget
   3  transaction_attribute
   2  lock_mode
   1  jpa_version
   1  sql_generated_column
   1  sql_unique_constraint
```

이미 락이 걸린 자리는 잡힌다. `AlertRepository.java:34`에서 `PESSIMISTIC_WRITE`, `KataUser.java:15`에서 `@Version`이 나왔다.

락이 없는 조회 후 저장 자리는 잡히지 않는다. `AlertService.java`에서 나온 지점은 14행의 `@Transactional` 하나뿐이고, 16행부터 18행의 `findActive` 뒤 `save`는 어떤 규칙에도 걸리지 않는다. 설계가 이 부분을 모델에 맡긴 이유가 실제 출력으로 확인된다. 다만 모델이 그 자리를 후보로 내는지는 이번에 돌리지 않았으므로 추정이다.

인용 좌표 게이트는 `gates/citation.py`의 `check_citations`와 `check_coordinates`가 있고, 경로와 줄과 인용문을 대조한다. 그대로 쓴다.

## 단계 2. 픽스처

### 양쪽 빨간불이 실측으로 성립한다

`evidence/review-rerun-summary.json`은 락이 없는 `AlertService`에 두 요청을 100회씩 보낸 결과다.

| 조건 | 설계에서의 자리 | 완료 | 중복 | 요청 오류 |
| --- | --- | ---: | ---: | ---: |
| `NEW_TOGETHER`. 같은 사용자, 같은 조건, 같은 시작 신호 | 충돌율 100%, 전략 없음 | 100 | 100 | 0 |
| `DIFFERENT_USERS`. 다른 사용자, 같은 조건, 같은 시작 신호 | 충돌율 0%, 전략 없음 | 100 | 0 | 0 |
| `NEW_SEQUENTIAL`. 앞 요청 커밋 뒤 호출 | 경합 1 | 100 | 0 | 0 |

첫 행이 "100%에서 깨져야 한다"를, 둘째 행이 "0%에서 깨지지 않아야 한다"를 채운다. 셋째 행은 경합이 없으면 깨지지 않는다는 것을 보여 주므로, 깨짐의 원인이 동시 진입이라는 설명과 맞는다.

이 측정은 경합 2에서만 한 것이다. 설계는 경합 최대에서 빨간불을 돌리므로 경합 30에서의 결과는 추정이다. 경합 2에서 100회 모두 깨졌으므로 경합이 늘어 깨지지 않게 될 근거는 없다.

### 인터페이스가 기존 테스트에 1:1로 대응한다

`AlertSubscriptionTest`가 이미 가진 것을 인터페이스 메서드에 맞춰 보면 새로 만들 것이 거의 없다.

| 메서드 | 기존 코드 | 비고 |
| --- | --- | --- |
| `request(keyIndex, seq)` | `new SubscribeCommand(userId, 10, PLAY_DATE, "09:00-10:00")` | `keyIndex`를 `userId`로 쓰면 키가 갈린다. 147행이 다른 사용자로 그렇게 했다 |
| `key(request)` | 사용자·코트·날짜·시간대 | 명세의 락 키 |
| `invoke(request)` | `service.subscribe(command)` | 프록시를 거쳐야 한다. 84행이 그것을 검사한다 |
| `check()` | 255행 `activeIdsByCondition`. 조건별 행 ID를 모아 2개 이상이면 중복 | 그대로 불변식 쿼리다 |
| `reset()` | `DELETE FROM alert_subscriptions`, 사용자 행 INSERT | 사용자 행은 외래 키 대상이라 `keyIndex` 수만큼 넣어야 한다. 기존 테스트는 1과 2만 넣는다 |

마지막 행이 픽스처 생성 시 놓치기 쉬운 자리다. 충돌율 10%나 50%를 만들려면 키가 여러 종류여야 하고, 키마다 사용자 행이 미리 있어야 한다. 생성 프롬프트에 "`request`가 만들 수 있는 모든 키의 선행 조건을 `reset`이 준비한다"를 넣는다.

### 키 단위가 전략마다 달랐다

기존 코드의 세 전략은 서로 다른 단위로 잠근다.

| 전략 | 기존 코드가 잠그는 단위 | 불변식 범위와의 관계 |
| --- | --- | --- |
| 비관적 락 | `kata_users` 행, 즉 사용자 | 사용자가 같으면 다른 시간대도 직렬화한다. 넓다 |
| 낙관적 락 | `kata_users.version`, 즉 사용자 | 같다 |
| Redis | `AlertLockKey`. 코트·날짜·시간대, 사용자 없음 | 다른 사용자끼리도 직렬화한다. 넓다 |

이 차이를 그대로 두고 비교하면 Redis의 충돌율에는 다른 사용자의 요청까지 들어간다. 그래서 설계에 "밖에서 감싸는 어댑터는 픽스처의 `key`로 잠그고 대상의 키 생성 코드를 쓰지 않는다"를 추가했고, `DistributedAlertService`는 키가 코드에 박혀 있어 재사용 목록에서 뺐다. `RedisSpinLock`만 가져온다.

비관적 락이 사용자 행을 잠그는 것은 전략 자체의 성질이라 바꿀 수 없다. 픽스처가 `keyIndex`를 사용자에 대응시키면 비관적 락의 단위와 픽스처 키가 일치하므로 이 시험대에서는 문제가 없다. 다른 워크스페이스에서는 루브릭의 `key_scope` 축이 이 차이를 잡아야 한다.

### 분포 통계를 낼 수 있는가

기존 테스트는 요청마다 걸린 시간을 리스트로 모은다. `LockComparisonTest`의 `requestMillis`와 `RetryJitterComparisonTest`의 `requestMillis`가 그것이고, 후자는 이미 p50과 p95와 최대값을 낸다. 백분위와 히스토그램은 그 리스트에서 바로 계산되므로 측정 쪽에 새로 넣을 것은 집계 함수뿐이다.

표본 하한이 격자의 회차 수를 정한다. `LockComparisonTest`는 전략당 요청 200건이라 설계의 기준으로는 p99를 낼 수 없고 p95까지만 낼 수 있다. 경합 2에서 p99를 내려면 500회차가 필요하고, 그 비용은 회차당 13ms 안팎이라 7초 정도다. 경합 30은 회차당 요청이 30건이므로 34회차면 1,000건을 넘는다. 회차 수를 경합 수에 반비례로 잡으면 칸마다 표본이 비슷해지고 실행 시간도 고르게 된다.

## 단계 3. 어댑터

다섯 전략 가운데 `src/main`에 있는 것은 셋이다. `PessimisticAlertService`, `OptimisticAlertService`와 `OptimisticSubscriptionAttempt`, `RedisSpinLock`이다. `synchronized`와 `ReentrantLock`은 `src/main`에 한 건도 없다. 추출기의 `synchronized_block`과 `jvm_wait_signal` 규칙이 0건을 낸 것이 그 확인이다. 둘은 라이브러리에 새로 만든다.

불변식 테스트로 어댑터를 판정하는 방식은 F-3에서 이미 돌았다. `evidence/lock-comparison-run1.log`의 요약 줄이다.

```
LOCK_SUMMARY strategy=PESSIMISTIC rounds=100 duplicates=0 requestErrors=0 medianRequestMs=9.765 medianRoundMs=11.517 optimisticConflicts=0
LOCK_SUMMARY strategy=OPTIMISTIC  rounds=100 duplicates=0 requestErrors=0 medianRequestMs=14.024 medianRoundMs=16.971 optimisticConflicts=100
```

두 전략 모두 `duplicates=0`이고 `requestErrors=0`이다. 설계의 판정 조건이 그대로 이 두 값이다.

Redis 어댑터는 Testcontainers로 Redis를 띄우는 테스트가 `TtlUnderrunTest` 등에 이미 있으므로 환경 구성은 확인된다. 다만 지금 Docker가 꺼져 있어 이미지가 로컬에 있는지는 보지 못했다.

## 단계 4. 실행과 스코어카드

### 지표의 신호가 전략마다 있는가

| 전략 | 충돌 신호 | 실패 신호 | 판정 |
| --- | --- | --- | --- |
| 낙관적 락 | `RetryMetrics`의 `conflictCount` | `exhaustedCount`와 예외 | 확인. 위 로그의 `optimisticConflicts=100` |
| Redis | `SubscribeOutcome.waitMillis`와 `NOT_ACQUIRED` | `NOT_ACQUIRED`, `LEASE_TOO_SHORT` | 확인. `DistributedAlertService`가 이미 보고한다 |
| 비관적 락 | 애플리케이션에 없음 | 예외 | 수정. `Innodb_row_lock_waits` 상태값의 회차 전후 차이로 바꿨다 |
| `ReentrantLock` | `tryLock()` 실패 | 없음 | 추정. 새로 만든다 |
| `synchronized` | 없음. 진입 전후 시각 차이만 | 없음 | 추정. 임계값은 Redis 왕복 지연보다 크게 잡아야 노이즈와 구별된다 |

비관적 락의 신호를 DB 상태값으로 바꾼 것은 설계의 "호출자 경계에서 잰다"에서 벗어난다. 그래도 패치 안에 타이머를 넣는 것보다 낫다. 패치는 모델이 만드는 코드라 타이머 위치가 실행마다 달라질 수 있고, DB 상태값은 어느 패치에서도 같은 자리다.

### 경합 축과 풀 크기

`evidence/retry-jitter-summary.json`에서 대기 없는 재시도의 결과만 뽑았다.

| 경합 수 | 충돌율 | p50 | p95 |
| ---: | ---: | ---: | ---: |
| 2 | 0.333 | 15.6ms | 23.9ms |
| 10 | 0.818 | 48.8ms | 82.4ms |
| 30 | 0.935 | 220.9ms | 337.7ms |

경합 수를 올리면 충돌율과 지연이 함께 오르는 것이 보이므로 축으로 쓸 수 있다. 이 측정은 풀을 40으로 올리고 한 것이다. `src/test/resources/application.properties`의 기본값은 `maximum-pool-size=4`이고, 그 값으로 경합 10을 돌리면 다섯 번째 요청부터 커넥션을 기다린다. 설계에 "실행기가 풀 값을 덮어쓴다"를 추가했다.

충돌율 10%와 50%는 어떤 기존 측정에도 없다. 설계의 새 축이고 추정이다.

### 실행 시간

| 기록 | 조건 수 | 소요 |
| --- | ---: | --- |
| `lock-comparison-run1.log` | 2 전략 × 100회차 | 17.4초 |
| `review-rerun.log` | 5 조건 × 100회차 | 21.0초 |
| `retry-jitter-run1.log` | 12 조건 | 3분 13초 |

조건 하나가 8초에서 16초다. 전략 5 × 경합 3 × 충돌율 4의 60칸을 3회 돌리면 40분에서 50분이다. 작업 시간 축을 더하면 두 배가 되므로 기본값에서 뺐다. 경합 30의 칸은 p50이 220ms라 회차 수를 줄여야 상한 안에 든다.

2026-12-02에 실제로 돌린 전체 격자는 전략 없음을 포함한 72칸을 3회 반복해 37분 21초가 걸렸다. 게이트 세 개를 포함한 값이고, 기록은 `phase2/taskF/alert-kata/evidence/bench/full-grid-run1.log`에 있다. 추정과 같은 자릿수다.

### 집계

`evidence/summarize-fair-queue.py`가 SUMMARY 줄을 `key=value`로 파싱해 JSON을 만든다. 로그가 UTF-16으로 저장되는 것까지 처리한다. 그대로 가져온다.

## 단계 5. 해석

재현 목표 칸은 F-3의 결과다. 3회 중앙값으로 비관적 락이 요청 11.831ms, 낙관적 락이 15.569ms였고, 조건은 같은 사용자 두 요청이 항상 겹치는 충돌율 100%, 경합 2다. 툴의 첫 run에서 이 칸이 같은 방향으로 나오지 않으면 툴이 틀린 것이다.

루브릭 형식은 `claim.rubric.yaml`이 축별 칸과 하한과 `aggregate: none`을 쓰고, `validate.check_dimension_sync`가 루브릭 축과 출력 스키마의 축을 대조한다. 축만 바꾼다.

## 오케스트레이션

`llm_client.create_client`는 `claude`와 `codex` 두 공급자를 받고, 샌드박스를 `read-only`와 `workspace-write`로 가른다. 설계의 쓰기 범위 규약은 프롬프트가 아니라 이 값으로 집행된다. 단계 1과 5는 읽기 전용, 단계 2와 3은 사본 디렉터리에 쓰기로 둔다.

## 수정한 것

검토 중에 설계에 넣은 것이 넷이다.

1. 비관적 락의 충돌 신호를 `Innodb_row_lock_waits` 차이로 바꿨다.
2. 밖에서 감싸는 어댑터는 픽스처의 `key`로만 잠그고, `DistributedAlertService`를 재사용 목록에서 뺐다.
3. 실행기가 커넥션 풀 값을 덮어쓰고 리포트에 적는다.
4. 작업 시간 축을 기본에서 끄고, 실행 시간 추정을 적었다.

## 실제 run에서 확인된 것

2026-12-02에 툴을 `alert-kata`에 실제 모델로 두 번 돌렸다. 기록은 `.codex/skills/lock-benchmark-agent/runs/alert-kata-01`과 `alert-kata-02`에 있다.

| 단계 | 결과 | 판정 |
| --- | --- | --- |
| 1 발견, 모델 부분 | 세 세션이 모두 `AlertService.subscribe`를 `read_modify_write`로 냈다. 인용 하나가 좌표 게이트에서 걸렸다 | 확인 |
| 2 픽스처 | 두 번째 run에서 READY. 1회차 `boundary` 미달, 2회차 `out_of_scope` 좌표 아홉 개 부재, 3회차 통과 | 확인 |
| 2 양쪽 빨간불, 경합 10 | 100%에서 30회차 270건 유실, 0%에서 0건 | 확인 |
| 3 어댑터 | 생성된 테스트가 어댑터 넷과 변형 둘을 맞게 붙였다 | 확인 |
| 4 격자 | 48칸 전부 측정. 수치가 손으로 쓴 픽스처와 거의 같다 | 확인 |
| 5 해석 | 분석·반론·채점이 돌고 게이트와 하한이 정제를 일으켰다 | 확인 |

설계가 미리 보지 못한 것이 넷 드러났고 전부 고쳤다.

1. 모델에게 최상위 스키마 파일만 보여 주면 `$ref` 너머의 필드를 모른다. 첫 run의 픽스처 다섯이 전부 명세 스키마에서 걸렸다. 참조를 풀어 넣은 스키마 사본을 준다.
2. 라이브러리 jar를 갈아끼우지 않으면 맞는 코드가 컴파일 게이트에서 떨어진다. runner가 시작할 때 설치한다.
3. mvn 출력을 끝나고 쓰면 상한에 걸릴 때 전부 잃고, runner도 예외로 멈춰 리포트가 쓰이지 않는다. 출력을 파일로 바로 흘리고, 어디서 멈춰도 리포트를 쓴다.
4. 반론이 낸 반대 칸에 그 칸에 없는 지표가 들어가면 채점이 미판정으로 끝난다. 코드가 걸러 넘긴다.

설계를 바꾼 것도 하나 있다. 반복이 1회면 산포가 0이라 산포 표시가 어느 칸에도 붙지 않고, 한 회차의 특이값이 그대로 결론으로 간다. 생성된 픽스처의 격자에서 비관적 락 경합 10 충돌 0.1의 p95가 64ms로 나왔는데 3회 반복한 손 측정에서는 24ms였다. 해석에 쓰는 격자는 반복이 둘 이상이어야 한다.

## 남은 추정

실행으로 확인하지 못한 것이 넷이다. 다음 작업의 첫 확인 대상이다.

- 모델이 `AlertService.subscribe`를 후보로 내는가. 세 세션을 돌려 본다.
- 경합 30에서 양쪽 빨간불이 같은 결과를 내는가.
- 충돌율 10%와 50%에서 `request`가 만든 키 분포가 설계값과 맞는가. 실행기가 관측 충돌율을 설계 충돌율 옆에 적으면 확인된다.
- `synchronized`의 시간 임계값이 노이즈와 구별되는가. G-1이 잰 Redis 왕복 0.5ms를 기준으로 잡는다.
