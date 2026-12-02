# lock-benchmark-agent

워크스페이스 경로를 주면 락이 필요한 자리를 찾고, 다섯 락 전략을 같은 조건에서 측정해 리포트를 내는 공용 툴이다. 설계는 [plan.md](../../../phase2/taskG/task4/plan.md), 실현 가능성 검토는 [feasibility.md](../../../phase2/taskG/task4/feasibility.md)에 있다.

## 구성

| 자리 | 경로 | 상태 |
| --- | --- | --- |
| 측정 라이브러리 | [bench-core/](bench-core/) | 있음. 픽스처 계약, 어댑터, 격자 실행, 분포 집계, 양쪽 빨간불, 진입점 `BenchHarness` |
| 발견 | `pipeline/prompts/discover.md`, `pipeline/gates/discovery.py`, `pipeline/gates/sites.py` | 있음. 세션 셋 합집합, 좌표 게이트 |
| 픽스처 생성과 게이트 | `pipeline/prompts/fixture_gen.md`, `fixture_refine.md`, `pipeline/runner.py` | 있음. 스키마·좌표·파일 게이트, mvn 으로 컴파일·순차·양쪽 빨간불 |
| 픽스처 반론·채점 | `pipeline/rubrics/fixture.rubric.yaml` | 루브릭만 있음. 프롬프트와 runner 연결은 다음 조각 |
| 어댑터 패치 생성 | | 없음 |
| 격자 실행과 스코어카드 | `bench-core` 의 `GridRunner` | 있음. runner 연결은 다음 조각 |
| 해석 | `pipeline/rubrics/interpretation.rubric.yaml` | 루브릭만 있음 |
| 리포트 | | 없음 |

## 확인하는 방법

리허설은 LLM 없이 돈다.

```powershell
python tests/run_tests.py
```

측정 라이브러리는 Docker 없이 돈다.

```powershell
$env:JAVA_HOME = 'C:\Users\PC-220627-03\jdk-25\jdk-25.0.4.1+1'
$env:Path = "$env:JAVA_HOME\bin;$env:Path"
cd bench-core; mvn -B -ntp install
```

`install` 까지 해야 대상 워크스페이스의 테스트가 `com.thinking.bench:bench-core` 를 찾는다.

## 돌리는 방법

```powershell
python pipeline/runner.py --workspace <대상 경로> --dry-run
python pipeline/runner.py --workspace <대상 경로> --stage discover
python pipeline/runner.py --workspace <대상 경로> --env KATA_DB_PASSWORD=test
```

대상은 읽기만 한다. 사본이 `runs/<run-id>/workspace/` 에 생기고 모든 쓰기는 거기서 일어난다. 사본의 pom 에 `bench-core` 테스트 의존성이 없으면 runner 가 넣는다.

run 폴더에 남는 것은 `ledger.jsonl`, `sites.json`, `discover.s{1,2,3}.json`, `candidates.json`, 후보마다 `cand-NN.fixture_gen.i1.json`, `cand-NN.gates.i1.json`, `cand-NN.gates.i1.log`, `cand-NN.fixture.json` 이다.

## 재사용과 새로 만든 것

| 가져온 것 | 어디서 | 그대로인가 |
| --- | --- | --- |
| `stages/scripts/{llm_client,claude_client,codex_client,textio}.py` | source-evidence-agent | 그대로 |
| `gates/sites.py`, `rules/concurrency_sites.yaml` | source-evidence-agent | 그대로 |
| `validate.py` 의 `validate_output` | source-evidence-agent | 함수 하나만 |
| `payload.py` 의 `block`·`compose`·`check_blocking` | source-evidence-agent | 허용 표는 새로 |
| 격자·SUMMARY·3회 중앙값 관례, `RedisSpinLock` 의 동작 | alert-kata | 도메인 명사를 빼고 다시 씀 |

오케스트레이션(`runner.py`), 좌표 게이트, 세션 병합, 스키마, 프롬프트, 루브릭, 측정 라이브러리는 새로 만들었다.
