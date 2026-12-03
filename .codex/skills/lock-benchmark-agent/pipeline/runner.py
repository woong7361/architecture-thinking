"""락 벤치마크 자동화 에이전트 runner.

단계 그래프는 설계(phase2/taskG/task4/plan.md)의 다섯 단계다. 이 판본은 1 발견과 2 픽스처의 결정적 게이트까지
돈다. 픽스처의 반론·채점과 3~5 단계는 다음 조각에서 붙는다.

    workspace ─복사→ run/workspace
      ─→ discover ×3 (서로 못 봄) ─→ 좌표 게이트 ─→ 병합·일치 수 ─→ candidates.json
      ─→ 후보마다 fixture_gen ─→ 스키마·좌표·파일 게이트 ─→ mvn 게이트(컴파일·순차·양쪽 빨간불)
             ├ 통과 → <cand>.fixture.json (status=GATES_PASSED)
             └ 탈락 → fixture_refine (상한 2) → 넘으면 status=FIXTURE_FAILED

대상 워크스페이스는 읽기만 한다. 모든 쓰기는 run 폴더 아래 사본에서 일어난다. 생성 단계는 그 사본을
작업 폴더로 받고, 읽기 단계는 읽기 전용 샌드박스로 돈다.

`source-evidence-agent/pipeline/runner.py` 를 복사하지 않았다. 그쪽은 출처 스냅샷과 주장 집합에 묶여 있고
이 하네스에는 그 대상이 없다. 도메인 중립인 잎 파일(클라이언트, textio, 지점 추출기)만 복사하고
오케스트레이션은 새로 썼다.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

PIPELINE_DIR = Path(__file__).resolve().parent
SKILL_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

from gates.coordinates import check_evidence, check_location, violation  # noqa: E402
from gates.discovery import merge_sessions  # noqa: E402
from gates.interpretation import (  # noqa: E402
    METRICS, check_all as check_interpretation, check_empty_cells, compact_scorecard, index_cells,
    metric_value,
)
from gates.sites import extract_sites, load_rules  # noqa: E402
from stages.scripts import payload as P  # noqa: E402
from stages.scripts.llm_client import SANDBOX_READ_ONLY, SANDBOX_WORKSPACE_WRITE, create_client  # noqa: E402
from stages.scripts.textio import harden_stream, run_command  # noqa: E402
from validate import (  # noqa: E402
    check_axis_sync, check_axis_sync_flat, check_scores_in_basis, inline_refs, validate_output,
)
import workspace as W  # noqa: E402

for stream in (sys.stdout, sys.stderr):
    harden_stream(stream)

RUNS_DIR = SKILL_ROOT / "runs"
RULES_DIR = PIPELINE_DIR / "rules"
PROMPTS_DIR = PIPELINE_DIR / "prompts"
SCHEMAS_DIR = PIPELINE_DIR / "schemas"
BENCH_CORE_DIR = SKILL_ROOT / "bench-core"
BENCH_CORE_VERSION = "0.1.0"

DISCOVER_SESSIONS = 3
FIXTURE_REFINE_CAP = 2
STAGE_ATTEMPTS = 2

RUBRICS_DIR = PIPELINE_DIR / "rubrics"

SCHEMA_BY_STAGE = {
    "discover": "discover_output.schema.json",
    "fixture_gen": "fixture_gen_output.schema.json",
    "fixture_refine": "fixture_gen_output.schema.json",
    "fixture_critique": "fixture_critique_output.schema.json",
    "fixture_eval": "fixture_eval_output.schema.json",
    "analyze": "analysis_output.schema.json",
    "refine": "analysis_output.schema.json",
    "critique": "critique_output.schema.json",
    "eval": "interpretation_eval_output.schema.json",
}
INTERPRET_REFINE_CAP = 2



def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class Ledger:
    """run 하나의 전체 이력. 재시도와 실패와 재사용까지 한 줄씩 남긴다."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, kind: str, **fields) -> None:
        record = {"at": now(), "kind": kind, **fields}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 워크스페이스

def relative_files(root: Path, base: Path, suffixes: tuple[str, ...]) -> list[str]:
    if not base.exists():
        return []
    return sorted(
        p.relative_to(root).as_posix()
        for p in base.rglob("*")
        if p.is_file() and p.suffix in suffixes and "target" not in p.parts
    )


def workspace_block(workspace: Path) -> dict:
    return {
        "root": str(workspace),
        "build": "maven" if (workspace / "pom.xml").exists() else "unknown",
        "main_java": relative_files(workspace, workspace / "src" / "main" / "java", (".java",)),
        "main_resources": relative_files(workspace, workspace / "src" / "main" / "resources", (".sql", ".properties", ".yml", ".yaml")),
        "test_files": relative_files(workspace, workspace / "src" / "test", (".java", ".sql", ".properties", ".yml", ".yaml")),
    }


def sites_block(workspace: Path) -> tuple[list[dict], dict]:
    rules = load_rules(RULES_DIR / "concurrency_sites.yaml")
    roots = [workspace / "src" / "main" / "java", workspace / "src" / "main" / "resources",
             workspace / "src" / "test" / "resources"]
    return extract_sites([r for r in roots if r.exists()], rules, workspace), rules


def expected_strategies(sites: list[dict], rules: dict) -> list[str]:
    """추출기가 찾은 지점에서 대상에 있는 전략을 유도한다.

    기대치를 하네스가 스스로 구하는 자리다. 픽스처가 "나는 이 전략을 지원하지 않는다"고 말하는 것을 그대로
    받아들이면 비우는 것이 언제나 통과하는 길이 된다. 규칙과 전략의 대응은 규칙 파일이 갖는다.
    """
    mapping = rules.get("strategy_evidence") or {}
    return sorted({mapping[site["rule"]] for site in sites if site["rule"] in mapping})


def fixture_contract_block() -> dict:
    source_dir = BENCH_CORE_DIR / "src" / "main" / "java" / "com" / "thinking" / "bench"
    # 구현을 요구하는 계약은 이름이 아니라 본문으로 준다. 라이브러리는 jar 로만 사본에 들어가므로 이름만 주면
    # 안 주는 것과 같고, 실제로 그래서 생성기가 "무엇을 채워야 하는지 알 수 없다"며 변형 둘을 비웠다.
    supporting = {
        name: (source_dir / f"{name}.java").read_text(encoding="utf-8")
        for name in ("VariantSpec", "InvariantResult", "Entry", "LockNotAcquiredException")
    }
    return {
        "dependency": f"com.thinking.bench:bench-core:{BENCH_CORE_VERSION} (test scope)",
        "interface": (source_dir / "BenchmarkFixture.java").read_text(encoding="utf-8"),
        "supporting_types": supporting,
        "entry_point": "com.thinking.bench.BenchHarness.run(fixture, Map<Strategy, LockAdapter> adapters, Map<String,Object> environment)",
        "adapters": {
            "NONE": "new com.thinking.bench.adapter.NoLockAdapter()",
            "SYNCHRONIZED": "new com.thinking.bench.adapter.SynchronizedAdapter(java.time.Duration.ofMillis(1))",
            "REENTRANT_LOCK": "new com.thinking.bench.adapter.ReentrantLockAdapter(false)",
            "REDIS": "new com.thinking.bench.adapter.RedisLockAdapter(redisCommands, lease, retryInterval, acquireWait, keyPrefix)",
        },
        "exceptions": ["com.thinking.bench.LockNotAcquiredException", "com.thinking.bench.RetryExhaustedException"],
        "gates": ["compile", "sequential", "breaks_at_full_conflict", "holds_at_zero_conflict"],
    }


def grid_block(args) -> dict:
    contentions = [int(x) for x in args.contentions.split(",")]
    max_contention = max(contentions)
    return {
        "contentions": contentions,
        "conflict_rates": [0.0, 0.1, 0.5, 1.0],
        "min_requests": args.min_requests,
        "max_contention": max_contention,
        # 0% 충돌율에서 경합 수만큼 서로 다른 키가 필요하다. 여유를 둔다.
        "keys_needed": max_contention + 2,
    }


# ---------------------------------------------------------------- 단계 호출

def call_stage(client, stage: str, blocks: dict, out_path: Path, raw_path: Path, model: str | None,
               ledger: Ledger, sandbox: str, work_dir: Path) -> dict:
    """단계 하나를 부른다. 전송 실패는 반복을 태우지 않고 그 자리에서 다시 부른다."""
    leaked = P.check_blocking(stage, list(blocks))
    if leaked:
        raise RuntimeError(f"{stage} payload 에 허용 표 밖의 키가 있다: {leaked}")
    prompt = P.read_prompt(PROMPTS_DIR / f"{stage}.md")
    body = P.compose(*(P.block(key, value) for key, value in blocks.items()))
    # 모델에는 다른 파일 참조를 풀어 넣은 스키마를 준다. 검증은 원본 스키마로 한다.
    schema_path = out_path.parent / "_schemas" / SCHEMA_BY_STAGE[stage]
    if not schema_path.exists():
        write_json(schema_path, inline_refs(SCHEMA_BY_STAGE[stage]))

    last: Exception | None = None
    for attempt in range(1, STAGE_ATTEMPTS + 1):
        try:
            client.run_prompt(system=prompt, user=body, output_schema=schema_path, output_path=out_path,
                              model=model, work_dir=work_dir, sandbox=sandbox,
                              raw_path=raw_path.with_suffix(f".attempt{attempt}.txt"))
            return read_json(out_path)
        except (RuntimeError, TimeoutError, ValueError) as exc:
            last = exc
            ledger.append("stage_failure", stage=stage, attempt=attempt, detail=str(exc)[:600])
            print(f"{stage} {attempt}번째 호출이 실패했다. 전송 실패는 반복을 태우지 않는다.", file=sys.stderr)
    raise SystemExit(f"{stage} 호출이 {STAGE_ATTEMPTS}번 모두 실패했다: {last}")


def mvn_env(args) -> dict[str, str]:
    env = dict(os.environ)
    if args.java_home:
        env["JAVA_HOME"] = args.java_home
        env["PATH"] = str(Path(args.java_home) / "bin") + os.pathsep + env.get("PATH", "")
    for item in args.env or []:
        key, _, value = item.partition("=")
        env[key] = value
    return env


def ensure_bench_core_installed(args, ledger: Ledger) -> None:
    """대상 사본이 참조하는 bench-core 를 로컬 저장소에 설치한다.

    설치를 빼먹으면 사본은 옛 jar 로 컴파일되고, 생성된 코드가 맞아도 컴파일 게이트에서 떨어진다. 첫 run 에서
    다섯 후보가 전부 그렇게 떨어졌다. 환경 문제가 산출물의 탈락으로 보이는 일이므로 runner 가 직접 막는다.
    """
    if args.skip_install:
        return
    mvn = shutil.which(args.mvn) or args.mvn
    result = run_command([mvn, "-B", "-ntp", "-q", "install", "-DskipTests"], cwd=BENCH_CORE_DIR,
                         timeout=args.timeout, env=mvn_env(args))
    ledger.append("bench_core_install", returncode=result.returncode)
    if result.returncode != 0:
        raise SystemExit(f"bench-core 설치가 실패했다:\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}")


def kill_tree(pid: int) -> str:
    """그 프로세스와 자손을 전부 죽인다. 무엇으로 죽였는지 돌려준다.

    mvn 만 죽이면 surefire 가 띄운 자식 JVM 이 살아남는다. 실제로 상한에 걸린 격자의 JVM 이 두 시간 더 돌면서
    로그에 측정값을 계속 썼고 테스트 컨테이너도 잡고 있었다. 그 상태로 다음 격자를 돌리면 두 측정이 같은
    컨테이너와 같은 CPU 를 나눠 쓰므로, 전략 차이가 아니라 남은 프로세스의 간섭을 재게 된다.
    """
    if os.name == "nt":
        result = run_command(["taskkill", "/F", "/T", "/PID", str(pid)])
        return f"taskkill rc={result.returncode}"
    import signal

    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
        return "killpg"
    except (OSError, ProcessLookupError) as exc:
        return f"killpg failed: {exc}"


class MvnResult:
    def __init__(self, returncode: int, stdout: str, timed_out: bool) -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.timed_out = timed_out


def run_mvn(args, workspace: Path, props: dict[str, str], test_class: str, log_path: Path,
            timeout: int | None = None) -> MvnResult:
    """mvn 을 돌리고 출력을 로그 파일로 바로 흘린다.

    출력을 메모리에 모았다가 끝나면 쓰는 방식은 상한에 걸리면 전부 잃는다. 격자가 30분을 넘긴 run 에서 실제로
    그랬다. 파일로 바로 쓰면 상한에 걸려도 어디까지 갔는지 남고, 벤치마크가 이미 쓴 JSON 은 그대로 쓸 수 있다.
    """
    import subprocess

    mvn = shutil.which(args.mvn) or args.mvn
    command = [mvn, "-B", "-ntp", "-Dbench=true"]
    command += [f"-D{key}={value}" for key, value in props.items()]
    command += [f"-Dtest={test_class}", "-Dsurefire.failIfNoSpecifiedTests=false", "test"]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    timed_out = False
    with log_path.open("wb") as log:
        log.write(f"$ {' '.join(command)}\n\n".encode("utf-8"))
        log.flush()
        # POSIX 에서는 프로세스 그룹을 따로 만들어 둔다. 그래야 상한에 걸릴 때 자손까지 한 번에 죽일 수 있다.
        process = subprocess.Popen(command, cwd=str(workspace), stdout=log, stderr=subprocess.STDOUT,
                                   env=mvn_env(args), start_new_session=(os.name != "nt"))
        try:
            returncode = process.wait(timeout=timeout or args.timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            how = kill_tree(process.pid)
            returncode = -1
            log.write(f"\n--- runner: time limit {timeout or args.timeout}s reached, "
                      f"killed the process tree ({how})\n".encode("utf-8"))
            try:
                process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                log.write(b"\n--- runner: the tree did not exit within 60s after the kill\n")
    raw = log_path.read_bytes()
    try:
        stdout = raw.decode("utf-8")
    except UnicodeDecodeError:
        stdout = raw.decode("cp949", errors="replace")
    return MvnResult(returncode, stdout, timed_out)


# ---------------------------------------------------------------- 단계 1 발견

def stage_discover(args, client, run_dir: Path, workspace: Path, ledger: Ledger, shared: dict) -> dict:
    sessions: list[dict] = []
    for number in range(1, DISCOVER_SESSIONS + 1):
        out_path = run_dir / f"discover.s{number}.json"
        raw_path = run_dir / f"discover.s{number}.raw.txt"
        if out_path.exists():
            output = read_json(out_path)
            ledger.append("reuse", stage="discover", session=number, path=str(out_path))
        else:
            blocks = {"WORKSPACE_JSON": shared["workspace"], "SITES_JSON": shared["sites"]}
            output = call_stage(client, "discover", blocks, out_path, raw_path, args.model, ledger,
                                SANDBOX_READ_ONLY, workspace)
            ledger.append("stage", stage="discover", session=number, path=str(out_path))

        schema = validate_output(output, SCHEMA_BY_STAGE["discover"])
        if schema["violations"]:
            ledger.append("schema", stage="discover", session=number, violations=schema["violations"])
            print(f"발견 세션 {number}의 산출이 스키마를 지나지 못했다. 그 세션은 비운다.", file=sys.stderr)
            sessions.append({"candidates": []})
            continue

        kept = []
        for index, candidate in enumerate(output.get("candidates", [])):
            point = f"s{number}[{index}]"
            violations = check_location(point, "target", candidate, workspace)
            violations += check_evidence(point, candidate.get("evidence", []), workspace)
            if violations:
                ledger.append("gate", stage="discover", session=number, point=point, violations=violations)
                continue
            kept.append(candidate)
        sessions.append({"candidates": kept})
        print(f"발견 세션 {number}: 후보 {len(output.get('candidates', []))}개 중 {len(kept)}개가 좌표 게이트를 지났다")

    merged = merge_sessions(sessions, args.candidate_cap)
    write_json(run_dir / "candidates.json", merged)
    ledger.append("merge", candidates=len(merged["candidates"]), cut=len(merged["cut"]))
    for candidate in merged["candidates"]:
        print(f"  {candidate['id']} 일치 {candidate['agreement']}/{merged['sessions']} "
              f"{candidate['kind']} {candidate['path']}#{candidate['method']}")
    return merged


# ---------------------------------------------------------------- 단계 2 픽스처

def fixture_file_gates(output: dict, workspace: Path, cid: str, expected: list[str]) -> list[dict]:
    """스키마를 지난 산출에 대해 좌표·인용·파일 실존과 쓰기 범위를 본다."""
    spec = output["spec"]
    violations = check_location(cid, "spec.target", spec["target"], workspace)
    violations += check_evidence(cid, spec.get("evidence", []), workspace)
    for index, item in enumerate(spec.get("out_of_scope", [])):
        violations += check_location(cid, f"spec.out_of_scope[{index}]", item, workspace)
    for item in output["files"]:
        if not (workspace / item["path"]).is_file():
            violations.append(violation("file_missing", cid, item["path"], "files 에 적은 파일이 사본에 없다"))
    if spec.get("candidate_id") != cid:
        violations.append(violation("schema_violation", cid, "spec.candidate_id",
                                    f"후보 id 가 다르다: {spec.get('candidate_id')}"))

    # 하네스가 더한 변형 구현은 신고와 실제가 맞아야 한다. 신고만 하고 안 쓰면 그 전략의 숫자가 어디서 왔는지 모른다.
    sources = spec.get("variant_sources") or {}
    impls = [item["path"] for item in output["files"] if item["role"] == "variant_impl"]
    for strategy in expected:
        entry = sources.get(strategy)
        if entry is None:
            violations.append(violation("variant_source_absent", cid, f"spec.variant_sources/{strategy}",
                                        "대상에 있다고 추출기가 본 전략인데 변형의 출처가 적혀 있지 않다"))
        elif entry["origin"] == "harness" and not impls:
            violations.append(violation("variant_impl_missing", cid, f"spec.variant_sources/{strategy}",
                                        "하네스가 더한 구현이라고 적었는데 variant_impl 역할의 파일이 없다"))
        elif entry["origin"] == "harness" and not entry.get("same_work"):
            violations.append(violation("same_work_absent", cid, f"spec.variant_sources/{strategy}",
                                        "하네스가 더한 구현은 invoke 와 같은 업무를 한다는 근거를 적어야 한다"))
    if impls and not any(e.get("origin") == "harness" for e in sources.values()):
        violations.append(violation("variant_impl_unclaimed", cid, impls[0],
                                    "variant_impl 파일이 있는데 어느 전략도 하네스 출처로 적혀 있지 않다"))
    return violations


def mvn_gate_violations(args, workspace: Path, run_dir: Path, cid: str, iteration: int,
                        test_class: str, grid: dict, expected: list[str]) -> tuple[list[dict], list[dict], str]:
    """컴파일과 게이트를 mvn 으로 돌린다. 위반 목록, 게이트 결과, 상태(PASS/FAIL/UNMEASURED)를 돌려준다.

    `expected` 는 추출기가 대상에 있다고 본 전략이다. 그 전략의 변형이 없거나 불변식을 어기면 게이트가 떨어지고,
    정제가 그것을 받아 닫을 수 있다. 격자까지 미루면 픽스처가 이미 닫혀 고칠 루프가 없다.
    """
    out_json = run_dir / f"{cid}.gates.i{iteration}.json"
    log_path = run_dir / f"{cid}.gates.i{iteration}.log"
    if out_json.exists():
        # 같은 run 을 이어 돌릴 때 이미 나온 게이트 결과는 다시 재지 않는다. 다시 재면 같은 산출물에 다른 판정이 붙는다.
        gates = read_json(out_json).get("gates", [])
        return _gate_violations(gates, cid, test_class)
    props = {
        "bench.mode": "gates",
        "bench.out": str(out_json),
        "bench.contentions": ",".join(str(c) for c in grid["contentions"]),
        "bench.minRequests": str(grid["min_requests"]),
        "bench.expect": ",".join(expected),
    }
    result = run_mvn(args, workspace, props, test_class, log_path)
    if not out_json.exists():
        tail = "\n".join(result.stdout.splitlines()[-40:])
        rule = "compile" if "COMPILATION ERROR" in result.stdout else "unmeasured"
        return ([violation(rule, cid, test_class, f"게이트 JSON 이 나오지 않았다. 로그 꼬리:\n{tail}",
                           verdict="violation" if rule == "compile" else "unmeasured")],
                [], "UNMEASURED")
    gates = read_json(out_json).get("gates", [])
    return _gate_violations(gates, cid, test_class)


def _gate_violations(gates: list[dict], cid: str, test_class: str) -> tuple[list[dict], list[dict], str]:
    violations = []
    status = "PASS"
    for gate in gates:
        if gate["status"] == "FAIL":
            status = "FAIL"
            violations.append(violation(gate["gate"], cid, test_class, gate["detail"]))
        elif gate["status"] == "UNMEASURED":
            status = "UNMEASURED" if status != "FAIL" else status
            violations.append(violation("unmeasured", cid, gate["gate"], gate["detail"], verdict="unmeasured"))
    return violations, gates, status


# 하네스가 쓸 수 있는 자리. 측정 대상인 src/main 은 건드리지 않는다.
#
# 패치를 src/main 이 아니라 여기에 두는 이유가 있다. 변형은 같은 업무를 다른 락으로 하는 형제 구현이므로 대상을
# 고칠 필요가 없고, 고치지 않으면 다섯 전략이 한 번에 컴파일되어 같은 JVM 과 같은 컨테이너에서 돈다. 전략마다
# 되돌리고 다시 올리면 무대가 갈라져 전략 차이가 아니라 실행 환경 차이를 재게 된다.
WRITE_SCOPE = ("src/test/",)


def outside_write_scope(laid: list[str], cid: str) -> list[dict]:
    """쓰기 범위 밖에 얹힌 것을 본다. 대상 코드가 움직이면 측정 대상 자체가 바뀐다."""
    return [violation("write_scope", cid, path, f"쓰기 범위 {WRITE_SCOPE} 밖에 얹혔다")
            for path in laid if not any(path.startswith(prefix) for prefix in WRITE_SCOPE)]


def files_block(output: dict, workspace: Path) -> list[dict]:
    """생성기가 쓴 파일의 경로와 내용. 반론과 채점이 파일을 찾아 읽을 필요 없이 받는다."""
    items = []
    for item in output["files"]:
        path = workspace / item["path"]
        items.append({"path": item["path"], "role": item["role"],
                      "content": path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""})
    return items


def access_sites_block(spec: dict, missed_sites: list[dict], extractor_sites: list[dict]) -> list[dict]:
    """boundary 축의 분모. 반론이 찾은 좌표와, 명세가 가리키는 파일 안의 추출기 지점을 합친다. 좌표만 있다.

    반론의 문장(`why_same_resource`)은 넘기지 않는다. 채점이 반론의 판단을 확인하는 일만 하게 되기 때문이다.
    """
    files = {spec["target"]["path"]} | {e["path"] for e in spec.get("evidence", [])}
    sites: list[dict] = []
    seen: set[tuple] = set()
    for item in missed_sites:
        key = (item["path"], tuple(item["lines"]))
        if key not in seen:
            seen.add(key)
            sites.append({"path": item["path"], "lines": list(item["lines"]), "source": "critique"})
    for site in extractor_sites:
        path, _, line = site["site"].rpartition(":")
        if path in files:
            key = (path, (int(line), int(line)))
            if key not in seen:
                seen.add(key)
                sites.append({"path": path, "lines": [int(line), int(line)], "source": "extractor",
                              "api": site.get("api")})
    return sites


def weak_axes(eval_output: dict, rubric: dict) -> list[dict]:
    """하한에 못 미친 축의 이름과 칸 조건. 점수 원문은 정제에 넘기지 않는다."""
    axes_by_id = {axis["id"]: axis for axis in rubric["axes"]}
    weak = []
    for item in eval_output.get("items", []):
        for axis_id, box in item.get("axes", {}).items():
            axis = axes_by_id.get(axis_id)
            if axis is None:
                continue
            if int(box["box"]) < int(axis["floor"]):
                weak.append({"axis": axis_id, "measures": axis["measures"], "floor": axis["floor"],
                             "boxes": axis["boxes"]})
    return weak


def stage_fixture_review(args, client, run_dir: Path, workspace: Path, ledger: Ledger, shared: dict,
                         cid: str, iteration: int, output: dict) -> tuple[list[dict], dict | None, str]:
    """게이트를 지난 픽스처에 반론과 채점을 돌린다. (하한 미달 축, 채점 산출, 상태)를 돌려준다.

    상태는 READY, WEAK, UNMEASURED 셋이다. 채점이 파일을 못 열었으면 미판정이고 정제를 태우지 않는다.
    """
    spec = output["spec"]
    files = files_block(output, workspace)

    critique_path = run_dir / f"{cid}.fixture_critique.i{iteration}.json"
    if critique_path.exists():
        critique = read_json(critique_path)
        ledger.append("reuse", stage="fixture_critique", candidate=cid, iteration=iteration)
    else:
        critique = call_stage(client, "fixture_critique",
                              {"SPEC_JSON": spec, "FILES_JSON": files, "WORKSPACE_JSON": shared["workspace"]},
                              critique_path, critique_path.with_suffix(".raw.txt"), args.model, ledger,
                              SANDBOX_READ_ONLY, workspace)
        ledger.append("stage", stage="fixture_critique", candidate=cid, iteration=iteration)
    schema = validate_output(critique, SCHEMA_BY_STAGE["fixture_critique"])["violations"]
    if schema:
        ledger.append("schema", stage="fixture_critique", candidate=cid, violations=schema)
        critique = {"missed_sites": []}
    missed = []
    for index, site in enumerate(critique.get("missed_sites", [])):
        bad = check_location(cid, f"missed_sites[{index}]", site, workspace)
        if bad:
            ledger.append("gate", stage="fixture_critique", candidate=cid, violations=bad)
            continue
        missed.append(site)

    access_sites = access_sites_block(spec, missed, shared["sites"])
    eval_path = run_dir / f"{cid}.fixture_eval.i{iteration}.json"
    if eval_path.exists():
        evaluation = read_json(eval_path)
        ledger.append("reuse", stage="fixture_eval", candidate=cid, iteration=iteration)
    else:
        evaluation = call_stage(client, "fixture_eval",
                                {"SPEC_JSON": spec, "FILES_JSON": files, "WORKSPACE_JSON": shared["workspace"],
                                 "ACCESS_SITES_JSON": access_sites, "RUBRIC_JSON": shared["fixture_rubric"]},
                                eval_path, eval_path.with_suffix(".raw.txt"), args.model, ledger,
                                SANDBOX_READ_ONLY, workspace)
        ledger.append("stage", stage="fixture_eval", candidate=cid, iteration=iteration)
    problems = validate_output(evaluation, SCHEMA_BY_STAGE["fixture_eval"])["violations"]
    problems += check_scores_in_basis(evaluation)["violations"]
    if problems:
        ledger.append("schema", stage="fixture_eval", candidate=cid, violations=problems)
        return [], evaluation, "UNMEASURED"
    unreadable = [p for item in evaluation.get("items", []) for p in item.get("unreadable", [])]
    if unreadable:
        ledger.append("unmeasured", stage="fixture_eval", candidate=cid, unreadable=unreadable)
        return [], evaluation, "UNMEASURED"
    weak = weak_axes(evaluation, shared["fixture_rubric"])
    ledger.append("verdict", stage="fixture_eval", candidate=cid, iteration=iteration,
                  weak=[w["axis"] for w in weak], access_sites=len(access_sites))
    # 정제가 같은 분모를 보고 닫을 수 있게 좌표 목록을 돌려준다. 판단이 아니라 좌표다.
    shared["last_access_sites"] = access_sites
    return weak, evaluation, "WEAK" if weak else "READY"


def stage_fixture(args, client, run_dir: Path, workspace: Path, ledger: Ledger, shared: dict,
                  candidate: dict) -> dict:
    """후보 하나의 픽스처를 닫는다. 생성 → 게이트 → 반론·채점 → 정제를 상한 안에서 반복한다."""
    cid = candidate["id"]
    grid = shared["grid"]
    previous: dict | None = None
    violations: list[dict] = []
    weak: list[dict] = []
    # 이 후보를 시작할 때 이미 얹혀 있던 것. 앞 후보가 쓴 파일을 이 후보의 산출로 세지 않는다.
    baseline_changes = W.paths_of(W.changes(workspace))

    def finish(status: str, iteration: int, output: dict | None, **extra) -> dict:
        record = {"candidate_id": cid, "status": status, "iteration": iteration,
                  "spec": output["spec"] if output else None,
                  "files": output["files"] if output else None,
                  "test_class": output["test_class"] if output else None, **extra}
        write_json(run_dir / f"{cid}.fixture.json", record)
        return record

    for iteration in range(1, FIXTURE_REFINE_CAP + 2):
        stage = "fixture_gen" if iteration == 1 else "fixture_refine"
        out_path = run_dir / f"{cid}.{stage}.i{iteration}.json"
        raw_path = run_dir / f"{cid}.{stage}.i{iteration}.raw.txt"
        blocks = {
            "CANDIDATE_JSON": candidate,
            "WORKSPACE_JSON": shared["workspace"],
            "GRID_JSON": grid,
            "FIXTURE_CONTRACT_JSON": shared["contract"],
            "EXPECTED_STRATEGIES_JSON": shared["expected_strategies"],
        }
        if stage == "fixture_refine":
            blocks["SPEC_JSON"] = previous["spec"]
            blocks["FILES_JSON"] = previous["files"]
            blocks["VIOLATIONS_JSON"] = violations
            blocks["WEAK_AXES_JSON"] = weak
            blocks["ACCESS_SITES_JSON"] = shared.get("last_access_sites", [])

        if out_path.exists():
            output = read_json(out_path)
            ledger.append("reuse", stage=stage, candidate=cid, iteration=iteration, path=str(out_path))
        else:
            output = call_stage(client, stage, blocks, out_path, raw_path, args.model, ledger,
                                SANDBOX_WORKSPACE_WRITE, workspace)
            ledger.append("stage", stage=stage, candidate=cid, iteration=iteration, path=str(out_path))
        previous = output

        # 기준선 대비 얹힌 것을 기록한다. 모델의 신고가 아니라 실제로 움직인 것이다.
        laid = W.added_since(workspace, baseline_changes)
        write_json(run_dir / f"{cid}.laid.i{iteration}.json", {"paths": laid})
        (run_dir / f"{cid}.laid.i{iteration}.diff").write_text(W.diff(workspace, laid), encoding="utf-8")
        ledger.append("laid", stage=stage, candidate=cid, iteration=iteration, paths=laid)

        violations = validate_output(output, SCHEMA_BY_STAGE[stage])["violations"]
        if not violations:
            violations = fixture_file_gates(output, workspace, cid, shared["expected_strategies"])
            violations += outside_write_scope(laid, cid)
        gates: list[dict] = []
        status = "FAIL"
        if not violations:
            violations, gates, status = mvn_gate_violations(args, workspace, run_dir, cid, iteration,
                                                            output["test_class"], grid,
                                                            shared["expected_strategies"])
        ledger.append("gate", stage=stage, candidate=cid, iteration=iteration, status=status,
                      violations=violations)

        if status == "UNMEASURED" and all(v.get("verdict") == "unmeasured" for v in violations):
            # 게이트 자체가 돌지 못했다. 산출물의 탈락이 아니므로 정제를 태우지 않고 멈춘다.
            print(f"{cid}: 게이트가 돌지 못했다. 원장을 보라.", file=sys.stderr)
            return finish("UNMEASURED", iteration, output, violations=violations)

        weak = []
        if status == "PASS" and not violations:
            weak, evaluation, review = stage_fixture_review(args, client, run_dir, workspace, ledger, shared,
                                                            cid, iteration, output)
            if review == "UNMEASURED":
                print(f"{cid}: 채점이 돌지 못했다. 원장을 보라.", file=sys.stderr)
                return finish("UNMEASURED", iteration, output, gates=gates, eval=evaluation)
            if review == "READY":
                print(f"{cid}: 게이트 통과, 세 축 모두 하한 이상 (iteration {iteration})")
                return finish("READY", iteration, output, gates=gates, eval=evaluation)
            print(f"{cid}: iteration {iteration} 게이트 통과, 하한 미달 축 {[w['axis'] for w in weak]} → "
                  f"{'정제' if iteration <= FIXTURE_REFINE_CAP else '상한 초과'}")
        else:
            print(f"{cid}: iteration {iteration} 위반 {len(violations)}건 → "
                  f"{'정제' if iteration <= FIXTURE_REFINE_CAP else '상한 초과'}")

    # 상한을 넘겼으면 이 후보가 얹은 것을 걷어낸다. 남겨 두면 다음 후보의 컴파일과 측정에 섞인다.
    reverted = W.revert(workspace, W.added_since(workspace, baseline_changes))
    ledger.append("terminal", candidate=cid, status="FIXTURE_FAILED", reason="refine_cap", reverted=reverted)
    print(f"{cid}: 얹은 것 {len(reverted)}개를 기준선으로 되돌렸다")
    return finish("FIXTURE_FAILED", FIXTURE_REFINE_CAP + 1, previous, violations=violations,
                  weak=[w["axis"] for w in weak], reverted=reverted)


# ---------------------------------------------------------------- 단계 4 격자

def stage_grid(args, run_dir: Path, workspace: Path, ledger: Ledger, cid: str, test_class: str,
               grid: dict, expected: list[str]) -> dict | None:
    """READY 픽스처로 격자를 돌려 스코어카드를 받는다. 모델은 이 단계에 없다.

    빈 칸의 이유를 닫힌 목록과 추출기 사실에 대고 검사한다. 모순이 있으면 그 표로 결론을 내지 않는다.
    """
    out_json = run_dir / f"{cid}.scorecard.json"
    if out_json.exists():
        ledger.append("reuse", stage="grid", candidate=cid, path=str(out_json))
        return read_json(out_json)
    props = {
        "bench.mode": "grid",
        "bench.out": str(out_json),
        "bench.contentions": ",".join(str(c) for c in grid["contentions"]),
        "bench.rates": ",".join(str(r) for r in grid["conflict_rates"]),
        "bench.minRequests": str(grid["min_requests"]),
        "bench.runs": str(args.runs),
    }
    if args.budget_ms:
        props["bench.budgetMs"] = str(args.budget_ms)
    result = run_mvn(args, workspace, props, test_class, run_dir / f"{cid}.grid.log", timeout=args.grid_timeout)
    if result.timed_out:
        ledger.append("timeout", stage="grid", candidate=cid, seconds=args.grid_timeout,
                      scorecard_written=out_json.exists())
    if not out_json.exists():
        ledger.append("unmeasured", stage="grid", candidate=cid, returncode=result.returncode,
                      tail="\n".join(result.stdout.splitlines()[-20:]))
        print(f"{cid}: 격자가 스코어카드를 내지 못했다. {cid}.grid.log 를 보라.", file=sys.stderr)
        return None
    # 상한에 걸렸어도 벤치마크가 JSON 을 다 썼으면 그 표는 유효하다. 프로세스가 끝나지 않은 것과 측정이 안 된 것은 다르다.
    scorecard = read_json(out_json)
    coverage = scorecard.get("coverage", {})
    violations = check_empty_cells(scorecard, expected)
    ledger.append("grid", candidate=cid, cells=coverage.get("measured"), empty=coverage.get("empty"),
                  covered=coverage.get("covered"), violations=violations)
    print(f"{cid}: 격자 {coverage.get('measured')}칸 측정, {coverage.get('empty')}칸 비움, "
          f"커버리지 {'통과' if coverage.get('covered') else '미달'}")
    if violations:
        for item in violations:
            print(f"{cid}: 격자 위반 {item['rule']} {item['where']} — {item['detail']}", file=sys.stderr)
        write_json(run_dir / f"{cid}.grid-violations.json", {"violations": violations})
        print(f"{cid}: 빈 칸의 이유가 사실과 어긋난다. 이 표로 결론을 내지 않는다.", file=sys.stderr)
        return None
    return scorecard


# ---------------------------------------------------------------- 단계 5 해석

def counter_cells_block(critique: dict, scorecard: dict) -> list[dict]:
    """반론이 낸 반대 칸의 좌표만. `why` 는 넘기지 않고, 없는 칸과 그 칸에 값이 없는 지표는 버린다.

    값이 없는 지표를 넘기면 채점자가 그것을 미판정 사유로 적어 판정 전체가 미판정이 된다. 실제로 비관적 락의
    wait_share 가 그렇게 들어와 READY 가 될 판정이 UNMEASURED 로 끝났다. 좌표의 실존은 판단이 아니라 사실이므로
    여기서 거른다.
    """
    cells = index_cells(scorecard)
    out = []
    for item in critique.get("counter", []):
        kept = []
        for ref in item.get("cells", []):
            try:
                key = (str(ref["strategy"]), int(ref["contention"]), float(ref["conflict_rate"]))
            except (KeyError, TypeError, ValueError):
                continue
            cell = cells.get(key)
            metric = ref.get("metric")
            if cell is None or metric not in METRICS or metric_value(cell, metric) is None:
                continue
            if metric in cell.get("latency_ms", {}).get("insufficient", []):
                continue
            kept.append({"strategy": ref["strategy"], "contention": ref["contention"],
                         "conflict_rate": ref["conflict_rate"], "metric": metric})
        if kept:
            out.append({"claim_id": item["claim_id"], "cells": kept})
    return out


def interpretation_weak_axes(evaluation: dict, rubric: dict) -> list[dict]:
    by_id = {axis["id"]: axis for axis in rubric["axes"]}
    weak = []
    inference = by_id["inference"]
    below = [i["claim_id"] for i in evaluation.get("inference", []) if int(i["box"]) < int(inference["floor"])]
    if below:
        weak.append({"axis": "inference", "measures": inference["measures"], "floor": inference["floor"],
                     "boxes": inference["boxes"], "claims": below})
    for axis_id in ("scope", "divergence"):
        axis = by_id[axis_id]
        if int(evaluation.get(axis_id, {}).get("box", 0)) < int(axis["floor"]):
            weak.append({"axis": axis_id, "measures": axis["measures"], "floor": axis["floor"],
                         "boxes": axis["boxes"]})
    return weak


def stage_interpret(args, client, run_dir: Path, ledger: Ledger, shared: dict, cid: str, spec: dict,
                    scorecard: dict) -> dict:
    """스코어카드를 읽어 권장과 조건 한정과 어긋남을 낸다. 분석 → 게이트 → 반론 → 채점 → 정제."""
    compact = compact_scorecard(scorecard)
    profile = shared["profile"]
    rubric = shared["interpretation_rubric"]
    previous: dict | None = None
    violations: list[dict] = []
    weak: list[dict] = []

    def finish(status: str, iteration: int, **extra) -> dict:
        record = {"candidate_id": cid, "status": status, "iteration": iteration, "analysis": previous, **extra}
        write_json(run_dir / f"{cid}.interpretation.json", record)
        return record

    for iteration in range(1, INTERPRET_REFINE_CAP + 2):
        stage = "analyze" if iteration == 1 else "refine"
        out_path = run_dir / f"{cid}.{stage}.i{iteration}.json"
        blocks = {"SCORECARD_JSON": compact, "SPEC_JSON": spec, "PROFILE_JSON": profile}
        if stage == "refine":
            blocks["CLAIMS_JSON"] = previous
            blocks["VIOLATIONS_JSON"] = violations
            blocks["WEAK_AXES_JSON"] = weak
        if out_path.exists():
            output = read_json(out_path)
            ledger.append("reuse", stage=stage, candidate=cid, iteration=iteration)
        else:
            output = call_stage(client, stage, blocks, out_path, out_path.with_suffix(".raw.txt"), args.model,
                                ledger, SANDBOX_READ_ONLY, run_dir)
            ledger.append("stage", stage=stage, candidate=cid, iteration=iteration)
        previous = output

        violations = validate_output(output, SCHEMA_BY_STAGE[stage])["violations"]
        if not violations:
            violations = check_interpretation(output, scorecard, profile)["violations"]
        ledger.append("gate", stage=stage, candidate=cid, iteration=iteration, violations=violations)
        weak = []
        if violations:
            print(f"{cid}: 해석 iteration {iteration} 게이트 위반 {len(violations)}건 → "
                  f"{'정제' if iteration <= INTERPRET_REFINE_CAP else '상한 초과'}")
            continue

        critique_path = run_dir / f"{cid}.critique.i{iteration}.json"
        if critique_path.exists():
            critique = read_json(critique_path)
        else:
            critique = call_stage(client, "critique", {"SCORECARD_JSON": compact, "CLAIMS_JSON": output},
                                  critique_path, critique_path.with_suffix(".raw.txt"), args.model, ledger,
                                  SANDBOX_READ_ONLY, run_dir)
            ledger.append("stage", stage="critique", candidate=cid, iteration=iteration)
        if validate_output(critique, SCHEMA_BY_STAGE["critique"])["violations"]:
            ledger.append("schema", stage="critique", candidate=cid, iteration=iteration)
            critique = {"counter": []}
        counter = counter_cells_block(critique, scorecard)

        eval_path = run_dir / f"{cid}.eval.i{iteration}.json"
        if eval_path.exists():
            evaluation = read_json(eval_path)
        else:
            evaluation = call_stage(client, "eval", {"SCORECARD_JSON": compact, "CLAIMS_JSON": output,
                                                     "COUNTER_CELLS_JSON": counter, "RUBRIC_JSON": rubric},
                                    eval_path, eval_path.with_suffix(".raw.txt"), args.model, ledger,
                                    SANDBOX_READ_ONLY, run_dir)
            ledger.append("stage", stage="eval", candidate=cid, iteration=iteration)
        problems = validate_output(evaluation, SCHEMA_BY_STAGE["eval"])["violations"]
        problems += check_scores_in_basis(evaluation)["violations"]
        if problems or evaluation.get("unreadable"):
            ledger.append("unmeasured", stage="eval", candidate=cid, iteration=iteration, problems=problems,
                          unreadable=evaluation.get("unreadable", []))
            print(f"{cid}: 해석 채점이 돌지 못했다. 원장을 보라.", file=sys.stderr)
            return finish("UNMEASURED", iteration, eval=evaluation, counter=counter)
        weak = interpretation_weak_axes(evaluation, rubric)
        ledger.append("verdict", stage="eval", candidate=cid, iteration=iteration, weak=[w["axis"] for w in weak])
        if not weak:
            print(f"{cid}: 해석 READY (iteration {iteration})")
            return finish("READY", iteration, eval=evaluation, counter=counter)
        print(f"{cid}: 해석 iteration {iteration} 하한 미달 축 {[w['axis'] for w in weak]} → "
              f"{'정제' if iteration <= INTERPRET_REFINE_CAP else '상한 초과'}")

    ledger.append("terminal", candidate=cid, status="INTERPRETATION_FAILED", reason="refine_cap")
    return finish("INTERPRETATION_FAILED", INTERPRET_REFINE_CAP + 1, violations=violations,
                  weak=[w["axis"] for w in weak])


# ---------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workspace", required=True, help="대상 워크스페이스. 읽기만 한다")
    parser.add_argument("--run-id", help="이어서 돌릴 run 폴더 이름")
    parser.add_argument("--stage", choices=["discover", "fixture", "grid", "interpret"], help="여기까지만 돌린다")
    parser.add_argument("--provider", default="claude")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=int, default=1800, help="모델 호출과 게이트 mvn 한 번의 상한, 초")
    # 한 후보의 격자 하나에 걸리는 상한이다. 후보가 여럿이면 그만큼 곱해진다. 반복 2회의 48칸 격자가 2시간을
    # 넘긴 적이 있어 4시간으로 둔다. 상한에 걸리면 벤치마크가 스코어카드를 쓰기 전에 죽으므로 그 후보의 측정은
    # 버려진다. 격자를 줄이려면 --contentions 나 --min-requests 나 --runs 를 줄인다.
    parser.add_argument("--grid-timeout", type=int, default=14400, help="격자 mvn 한 번의 상한, 초. 기본 4시간")
    parser.add_argument("--candidate-cap", type=int, default=5)
    parser.add_argument("--contentions", default="2,10,30")
    parser.add_argument("--min-requests", type=int, default=1000)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--budget-ms", type=int, help="지연 예산. 없으면 프로필의 latency_budget_ms, 그것도 없으면 200")
    parser.add_argument("--profile", help="트래픽 프로필 JSON. 없으면 조건부 권장을 낸다")
    parser.add_argument("--java-home", default=os.environ.get("JAVA_HOME"))
    parser.add_argument("--mvn", default="mvn")
    parser.add_argument("--env", action="append", help="mvn 에 넘길 환경 변수 KEY=VALUE. 반복 가능")
    parser.add_argument("--skip-install", action="store_true", help="bench-core 를 로컬 저장소에 설치하는 단계를 건너뛴다")
    parser.add_argument("--exclude", action="append",
                        help="사본에서 뺄 파일·폴더 이름 패턴. 반복 가능. 예: --exclude AlertKataFixture.java --exclude bench")
    parser.add_argument("--dry-run", action="store_true", help="LLM 을 부르지 않고 사본과 payload 만 만들어 본다")
    args = parser.parse_args()

    source = Path(args.workspace).resolve()
    if not (source / "pom.xml").exists():
        print(f"pom.xml 이 없다. 이 판본은 Maven 워크스페이스만 받는다: {source}", file=sys.stderr)
        return 2

    run_id = args.run_id or datetime.now().strftime("%Y-%m-%d_%H%M%S")
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(run_dir / "ledger.jsonl")

    fixture_rubric = yaml.safe_load((RUBRICS_DIR / "fixture.rubric.yaml").read_text(encoding="utf-8"))
    interpretation_rubric = yaml.safe_load((RUBRICS_DIR / "interpretation.rubric.yaml").read_text(encoding="utf-8"))
    drift = check_axis_sync(fixture_rubric, SCHEMA_BY_STAGE["fixture_eval"])["violations"]
    drift += check_axis_sync_flat(interpretation_rubric, SCHEMA_BY_STAGE["eval"])["violations"]
    if drift:
        for item in drift:
            print(f"판정 자산이 갈라졌다: {item['detail']}", file=sys.stderr)
        return 2
    profile = read_json(Path(args.profile)) if args.profile else None
    if args.budget_ms is None and profile and profile.get("latency_budget_ms"):
        args.budget_ms = int(profile["latency_budget_ms"])

    workspace, prepared = W.prepare(source, run_dir, args.exclude)
    write_json(run_dir / "workspace.json", prepared)
    ledger.append("workspace", **prepared)
    print(f"사본 기준선 {prepared['baseline'][:12]}"
          + (" (이어 돌림)" if prepared.get("reused") else f", 파일 {prepared.get('files')}개"))
    if not W.is_clean(workspace):
        # 이어 돌릴 때는 앞 run 이 얹은 픽스처가 남아 있는 것이 정상이다. 무엇이 얹혀 있는지만 보인다.
        for item in W.changes(workspace):
            print(f"  얹힌 것 {item['status']} {item['path']}")
    sites, site_rules = sites_block(workspace)
    expected = expected_strategies(sites, site_rules)
    shared = {
        "workspace": workspace_block(workspace),
        "sites": sites,
        "expected_strategies": expected,
        "contract": fixture_contract_block(),
        "grid": grid_block(args),
        "fixture_rubric": fixture_rubric,
        "interpretation_rubric": interpretation_rubric,
        "profile": profile,
    }
    write_json(run_dir / "sites.json", {"sites": sites, "expected_strategies": expected})
    ledger.append("run", source=str(source), workspace=str(workspace), sites=len(sites),
                  expected_strategies=expected)
    print(f"추출기가 본 대상에 있는 전략: {expected or '없음'}")

    if args.dry_run:
        print(f"run 폴더 {run_dir}")
        print(f"사본 {workspace}")
        print(f"main 자바 파일 {len(shared['workspace']['main_java'])}개, 지점 {len(shared['sites'])}개")
        for stage, keys in P.ALLOWED.items():
            if stage in SCHEMA_BY_STAGE:
                print(f"{stage:16s} 키 {list(keys)} 누출 {P.check_blocking(stage, list(keys)) or '없음'}")
        print(f"픽스처 루브릭 축 {[a['id'] for a in fixture_rubric['axes']]}")
        print(f"해석 루브릭 축 {[a['id'] for a in interpretation_rubric['axes']]}")
        print(f"프로필 {'있음' if profile else '없음. 조건부 권장을 낸다'}")
        return 0

    ensure_bench_core_installed(args, ledger)
    client = create_client(args.provider, project_dir=workspace, timeout_seconds=args.timeout)

    try:
        merged = stage_discover(args, client, run_dir, workspace, ledger, shared)
        if args.stage == "discover":
            return 0

        fixtures = [stage_fixture(args, client, run_dir, workspace, ledger, shared, candidate)
                    for candidate in merged["candidates"]]
        if args.stage == "fixture":
            return 0

        for record in fixtures:
            if record["status"] != "READY":
                ledger.append("skip", candidate=record["candidate_id"], stages=["grid", "interpret"],
                              reason=f"fixture status {record['status']}")
                continue
            scorecard = stage_grid(args, run_dir, workspace, ledger, record["candidate_id"], record["test_class"],
                                   shared["grid"], shared["expected_strategies"])
            if scorecard is None or args.stage == "grid":
                continue
            stage_interpret(args, client, run_dir, ledger, shared, record["candidate_id"], record["spec"],
                            scorecard)
        return 0
    except BaseException as exc:  # noqa: BLE001 - 어디서 멈췄는지를 원장에 남기고 리포트를 쓴 뒤 다시 던진다
        ledger.append("abort", error=type(exc).__name__, detail=str(exc)[:600])
        raise
    finally:
        # 리포트는 run 이 어디서 멈췄든 쓴다. 떨어진 후보와 빈 칸과 중단도 결과다.
        import report as REPORT  # noqa: E402
        (run_dir / "report.md").write_text(REPORT.render(run_dir), encoding="utf-8")
        ledger.append("report", path=str(run_dir / "report.md"))
        print(f"리포트 {run_dir / 'report.md'}")


if __name__ == "__main__":
    raise SystemExit(main())
