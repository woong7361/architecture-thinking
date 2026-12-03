# lock-benchmark-agent

워크스페이스 경로를 주면 락이 필요한 자리를 찾고, 다섯 락 전략을 같은 조건에서 측정해 리포트를 내는 공용 툴이다. 설계는 [plan.md](../../../phase2/taskG/task4/plan.md), 실현 가능성 검토는 [feasibility.md](../../../phase2/taskG/task4/feasibility.md)에 있다.

## 구성

| 자리 | 경로 | 상태 |
| --- | --- | --- |
| 측정 라이브러리 | [bench-core/](bench-core/) | 있음. 픽스처 계약, 어댑터, 격자 실행, 분포 집계, 양쪽 빨간불, 진입점 `BenchHarness` |
| 발견 | `pipeline/prompts/discover.md`, `pipeline/gates/discovery.py`, `pipeline/gates/sites.py` | 있음. 세션 셋 합집합, 좌표 게이트 |
| 픽스처 생성과 게이트 | `pipeline/prompts/fixture_gen.md`, `fixture_refine.md`, `pipeline/runner.py` | 있음. 스키마·좌표·파일 게이트, mvn 으로 컴파일·순차·양쪽 빨간불 |
| 픽스처 반론·채점 | `pipeline/prompts/fixture_critique.md`, `fixture_eval.md`, `pipeline/rubrics/fixture.rubric.yaml` | 있음. 채점에는 반론의 좌표만 넘어간다 |
| 어댑터 | 픽스처의 `variant()` | 워크스페이스에 비관적·낙관적 락 코드가 있을 때만. 없는 코드를 패치로 만드는 단계는 없다. 그 전략의 칸은 이유와 함께 비워진다 |
| 격자 실행과 스코어카드 | `bench-core` 의 `GridRunner`, `runner.py` 의 `stage_grid` | 있음 |
| 해석 | `pipeline/prompts/{analyze,critique,eval,refine}.md`, `pipeline/gates/interpretation.py`, `pipeline/rubrics/interpretation.rubric.yaml` | 있음. 칸 좌표·수치·실격·조건부·산포·표본 게이트 뒤에 반론과 채점 |
| 리포트 | `pipeline/report.py` | 있음. run 이 어디서 멈췄든 쓴다. 마지막 절이 판정 시트다 |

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
python pipeline/runner.py --workspace <대상 경로> --env KATA_DB_PASSWORD=test --profile profile.json
python pipeline/report.py --run-id <run-id>
```

대상은 읽기만 한다. 사본이 `runs/<run-id>/workspace/` 에 생기고 모든 쓰기는 거기서 일어난다. 사본의 pom 에 `bench-core` 테스트 의존성이 없으면 runner 가 넣는다. 같은 자리를 먼저 감싼 픽스처가 대상에 있으면 `--exclude <이름 패턴>` 으로 사본에서 뺀다. 가린 목록은 `blocked-paths.json` 에 남고, 가린다고 한 파일이 남아 있으면 runner 가 멈춘다.

실제 run 셋의 기록이 `runs/alert-kata-01`, `-02`, `-03` 에 있다. 01 은 하네스 결함 둘로 전부 떨어진 run, 02 는 손 픽스처가 사본에 있던 run, 03 은 그것을 가린 run 이다. `--stage` 로 발견, 픽스처, 격자, 해석 가운데 어디까지 돌릴지 정하고, 같은 `--run-id` 로 다시 돌리면 이미 있는 산출은 다시 부르지 않는다.

프로필이 없으면 해석은 전략 하나를 고르지 않고 격자 구역별 조건부 권장을 낸다. 프로필 형식은 설계 문서의 「프로필」절에 있다.

격자는 후보 하나당 `--grid-timeout` 초까지 돈다. 기본 4시간이고 후보가 여럿이면 그만큼 곱해진다. 반복 2회의 48칸 격자가 2시간을 넘긴 적이 있어 이 값으로 뒀다. 상한에 걸리면 그 후보의 측정은 버려지므로, 짧게 보려면 `--contentions`나 `--min-requests`나 `--runs`를 줄인다.

run 폴더에 남는 것은 `ledger.jsonl`, `sites.json`, `discover.s{1,2,3}.json`, `candidates.json`, 후보마다 `cand-NN.{fixture_gen,fixture_critique,fixture_eval}.i*.json`, `cand-NN.gates.i*.{json,log}`, `cand-NN.fixture.json`, `cand-NN.scorecard.json`, `cand-NN.{analyze,critique,eval}.i*.json`, `cand-NN.interpretation.json`, 그리고 `report.md` 다. 모델 응답 원문은 `*.raw.*.txt` 로 남는다.

## 재사용과 새로 만든 것

| 가져온 것 | 어디서 | 그대로인가 |
| --- | --- | --- |
| `stages/scripts/{llm_client,claude_client,codex_client,textio}.py` | source-evidence-agent | 그대로 |
| `gates/sites.py`, `rules/concurrency_sites.yaml` | source-evidence-agent | 그대로 |
| `validate.py` 의 `validate_output` | source-evidence-agent | 함수 하나만 |
| `payload.py` 의 `block`·`compose`·`check_blocking` | source-evidence-agent | 허용 표는 새로 |
| 격자·SUMMARY·3회 중앙값 관례, `RedisSpinLock` 의 동작 | alert-kata | 도메인 명사를 빼고 다시 씀 |

오케스트레이션(`runner.py`), 좌표 게이트, 세션 병합, 스키마, 프롬프트, 루브릭, 측정 라이브러리는 새로 만들었다.
