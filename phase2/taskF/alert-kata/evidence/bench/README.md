# G-4 벤치마크 증거

손으로 쓴 픽스처 [`AlertKataFixture`](../../src/test/java/com/thinking/tennis/kata/AlertKataFixture.java)에 다섯 전략을 붙여 [`LockBenchmarkTest`](../../src/test/java/com/thinking/tennis/kata/LockBenchmarkTest.java)로 돌린 기록이다. 측정 라이브러리는 [`bench-core`](../../../../../.codex/skills/lock-benchmark-agent/bench-core/)이고, 지표와 격자와 판정의 설계는 [plan.md](../../../../taskG/task4/plan.md)에 있다.

## 실행 명령

```powershell
$env:JAVA_HOME = 'C:\Users\PC-220627-03\jdk-25\jdk-25.0.4.1+1'
$env:Path = "$env:JAVA_HOME\bin;$env:Path"
$env:KATA_DB_PASSWORD = 'test'
# 작은 격자. 경합 2, 충돌율 1.0, 요청 200건, 1회
mvn -B -ntp -Dbench=true -Dbench.contentions=2 -Dbench.rates=1.0 -Dbench.minRequests=200 -Dbench.runs=1 -Dtest=LockBenchmarkTest test
# 전체 격자. 경합 2·10·30, 충돌율 0·0.1·0.5·1.0, 칸마다 1,000건 이상, 3회
mvn -B -ntp -Dbench=true -Dtest=LockBenchmarkTest test
```

테스트는 양쪽 빨간불과 순차 통과를 먼저 돌리고, 전부 통과하면 격자를 돌려 `scorecard-<시각>.json`을 쓴다. 그 뒤에 F-3의 결과가 재현되는지를 단언한다. 충돌율 1.0, 경합 2에서 비관적 락의 p50이 낙관적 락보다 작아야 한다.

## 파일

| 파일 | 무엇인가 |
| --- | --- |
| `scorecard-20261202-100808.json` | 작은 격자. 2026-12-02 10:08. 세 게이트 통과, 여섯 전략 모두 측정, F-3 재현 |
| `full-grid-run1.log` | 전체 격자의 원본 로그. `BENCH_GATE`, `BENCH_SUMMARY`, `BENCH_GOLDEN` 줄이 있다. 37분 21초 |
| `scorecard-20261202-104552.json` | 전체 격자의 스코어카드. 72칸 전부 측정, 빈 칸 0, 세 게이트 통과, F-3 재현 |
| `scorecard-20261202-104552.md` | 같은 것을 조건별 분포 표와 히스토그램과 순위로 옮긴 것. `render-scorecard.py`가 만든다 |

스코어카드의 칸 하나는 전략과 조건의 교차점이고, 지연은 최소·p50·평균·p90·p95·p99·최대·꼬리 비율·예산 초과율·히스토그램으로 들어 있다. 백분위는 표본 수가 하한에 못 미치면 `null`이 되고 그 통계의 이름이 `insufficient`에 들어간다. 세 번 반복한 산포가 10%를 넘은 통계는 `spread_exceeded`에 들어간다. 칸 형식은 plan.md의 「스코어카드의 칸」절과 같다.

## 작은 격자가 보여 준 것

| 게이트 | 결과 |
| --- | --- |
| 순차 통과 | 2개 키 통과 |
| 100% 충돌에서 깨짐 | 100회차 중 100회 위반 |
| 0% 충돌에서 안 깨짐 | 100회차 중 0회 위반 |

| 전략 | p50 ms | p95 ms | 최대 ms | 관측 충돌 | 위반 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 전략 없음 | 6.21 | 8.21 | 10.42 | 0% | 100 |
| synchronized | 6.57 | 8.51 | 11.02 | 50% | 0 |
| ReentrantLock | 6.53 | 8.94 | 13.80 | 50% | 0 |
| FakeRedisLock | 8.96 | 15.95 | 20.36 | 50% | 0 |
| 비관적 락 | 6.57 | 8.09 | 18.43 | 50% | 0 |
| 낙관적 락 | 11.70 | 14.36 | 42.80 | 50% | 0 |

요청 200건이라 p99는 비어 있다. 비관적 락의 관측 충돌 50%는 `Innodb_row_lock_waits`의 회차 전후 차이에서 나왔고, 다른 전략의 50%는 어댑터가 보고한 즉시 진입 실패에서 나왔다. 두 요청 중 하나가 기다리는 조건이므로 50%가 맞다.

이 표는 경합 2, 충돌율 100%의 한 칸이다. 전체 격자의 표와 해석은 [리포트](../../../../taskG/assignments/taskG-4.md)에 있다.

## 환경

Java 25.0.4.1, MySQL 8.4.8 REPEATABLE-READ, Redis 7.4-alpine, Testcontainers, HikariCP 풀 40, 논리 CPU 20. 값은 이 하드웨어와 컨테이너의 값이고 다른 환경으로 옮길 수 없다.
