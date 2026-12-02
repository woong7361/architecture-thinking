# bench-core

락 벤치마크 자동화 에이전트의 측정 라이브러리다. 설계는 [plan.md](../../../../phase2/taskG/task4/plan.md)에 있고, 이 모듈은 그 설계의 "만드는 순서" 1번과 2번이다. 도메인 명사가 없다. 대상 워크스페이스는 `BenchmarkFixture`를 구현해 붙인다.

## 무엇이 있는가

| 자리 | 클래스 | 하는 일 |
| --- | --- | --- |
| 픽스처 | `BenchmarkFixture` | 요청 생성, 키, 호출, 불변식 확인, 초기화. 명세와 시나리오가 이 한 객체다 |
| 전략 | `Strategy`, `LockAdapter`, `adapter/*` | 밖에서 감싸는 셋은 어댑터, 데이터 접근이 바뀌는 둘은 픽스처의 `variant` |
| 키 배정 | `KeyPlan` | 충돌율 r이면 round(N·r)건이 키 0을 함께 쓰고 나머지는 저마다 다른 키 |
| 실행 | `CellRunner`, `GridRunner` | 칸 하나와 격자 전체. 회차마다 reset, 같은 출발 신호, 불변식 확인 |
| 분포 | `LatencyStats`, `CellResult` | 최소·p50·평균·p90·p95·p99·최대·꼬리 비율·예산 초과율·히스토그램. 백분위는 표본이 충분할 때만 |
| 게이트 | `RedGates` | 양쪽 빨간불과 순차 통과. 통과·탈락·미판정 |
| 출력 | `Json` | 의존성 없는 스코어카드 JSON |

## 확인하는 방법

```powershell
$env:JAVA_HOME = 'C:\Users\PC-220627-03\jdk-25\jdk-25.0.4.1+1'
$env:Path = "$env:JAVA_HOME\bin;$env:Path"
mvn -B -ntp test
```

Docker가 필요 없다. 테스트는 메모리 안 카운터 픽스처로 돈다. 그 픽스처는 읽고 잠깐 멈춘 뒤 쓰므로 락이 없으면 갱신이 유실된다.

`RedGatesTest`가 게이트의 양방향 리허설이다. 맞는 픽스처는 세 게이트를 다 지나고, 결함을 하나씩 넣은 픽스처는 그 결함을 보는 게이트에서만 떨어진다.

| 결함 | 떨어지는 게이트 |
| --- | --- |
| 불변식이 항상 참 | 100% 빨간불 |
| `key()`는 keyIndex를 돌려주지만 `invoke`는 전부 같은 자원을 건드림 | 0% 빨간불 |
| `reset`이 키 셋만 준비 | 순차 통과 |

## 아직 없는 것

- Redis 어댑터의 테스트. Lettuce 연결이 필요하므로 대상 워크스페이스의 Testcontainers 테스트에서 확인한다.
- `alert-kata` 픽스처. 설계의 "만드는 순서" 3번이다.
