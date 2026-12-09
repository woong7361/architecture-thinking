"""락 벤치마크 자동화 에이전트 runner.

단계 그래프는 설계(phase2/taskG/task4/plan.md)의 다섯 단계다. 이 판본은 1 발견과 2 픽스처의 결정적 게이트까지
돈다. 픽스처의 반론·채점과 3~5 단계는 다음 조각에서 붙는다.

    workspace ─복사→ run/workspace
      ─→ discover ×3 (서로 못 봄) ─→ 위치 게이트 ─→ 자리 단위 병합·일치 수 ─→ candidates.json
      ─→ compress (한 번, 정제 없음) ─→ 묶음 게이트 ─→ compress_eval ─→ 통과 등급 미달은 폐기
             ─→ 상한 적용 ─→ selected.json
      ─→ 후보마다 fixture_gen ─→ 스키마·위치·파일 게이트 ─→ mvn 게이트(컴파일·순차·충돌율 100%와 0% 점검)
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
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

PIPELINE_DIR = Path(__file__).resolve().parent
SKILL_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

from gates.coordinates import check_evidence, check_location, violation  # noqa: E402
from gates.compression import check_all as check_compression, columns_of  # noqa: E402
from gates.discovery import apply_cap, merge_sessions  # noqa: E402
from gates.interpretation import (  # noqa: E402
    METRICS, check_all as check_interpretation, check_empty_cells, compact_scorecard, index_cells,
    metric_value,
)
from gates.sites import extract_sites, load_rules  # noqa: E402
from stages.scripts import payload as P  # noqa: E402
from stages.scripts.llm_client import SANDBOX_READ_ONLY, SANDBOX_WORKSPACE_WRITE, create_client  # noqa: E402
from stages.scripts.textio import harden_stream, run_command  # noqa: E402
from validate import (  # noqa: E402
    check_axis_sync, check_axis_sync_layered, check_scores_in_basis, inline_refs, validate_output,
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
# 축이 넷이고 합산하지 않으므로, 한 회차에 한 축만 닫히는 경우가 있다. 축을 늘릴 때 예산을 그대로 두면
# 상한 초과가 기본이 된다. 기록을 보고 다시 정한다.
FIXTURE_REFINE_CAP = 3
STAGE_ATTEMPTS = 2

RUBRICS_DIR = PIPELINE_DIR / "rubrics"

SCHEMA_BY_STAGE = {
    "discover": "discover_output.schema.json",
    "compress": "compress_output.schema.json",
    "compress_eval": "compress_eval_output.schema.json",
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
    rates = [int(x) for x in args.rates.split(",")]
    groups = [int(x) for x in args.groups.split(",")]
    return {
        "arrival_rates": rates,
        "group_sizes": groups,
        "send_for_s": args.send_for,
        "max_in_flight": args.max_in_flight,
        # 가장 빠른 속도와 가장 적은 쏠림이 가장 많은 자리를 쓴다. reset 은 그만큼을 준비해야 한다.
        "keys_needed": -(-(max(rates) * args.send_for) // max(1, min(groups))),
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
    #
    # 매번 다시 쓴다. 있으면 두는 방식으로 두었다가, 선언을 고친 뒤 이어 돌린 run 에서 모델이 옛 사본을 받아
    # 옛 형식으로 답하고 역할 침범으로 탈락했다. 파생물은 원본이 바뀌면 같이 바뀌어야 한다.
    schema_path = out_path.parent / "_schemas" / SCHEMA_BY_STAGE[stage]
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


JAVA_VERSION_RE = re.compile(r"Java version:\s*(?:1\.)?(\d+)")
POM_RELEASE_RE = re.compile(r"<(?:java\.version|maven\.compiler\.release|maven\.compiler\.source)>\s*"
                            r"(?:1\.)?(\d+)\s*</")


def required_release(workspace: Path, override: int | None) -> int | None:
    """대상이 요구하는 자바 릴리스. 명령줄 덮어쓰기가 있으면 그것이 실제로 쓰이는 값이다."""
    if override:
        return int(override)
    pom = workspace / "pom.xml"
    if not pom.exists():
        return None
    found = POM_RELEASE_RE.search(pom.read_text(encoding="utf-8"))
    return int(found.group(1)) if found else None


def maven_jdk_major(args, workspace: Path) -> int | None:
    """mvn 이 실제로 쓰는 JDK 의 주 버전. 설정값이 아니라 돌려 보고 읽는다."""
    mvn = shutil.which(args.mvn) or args.mvn
    try:
        result = run_command([mvn, "-B", "-ntp", "-version"], cwd=workspace, env=mvn_env(args), timeout=120)
    except Exception:
        return None
    found = JAVA_VERSION_RE.search(result.stdout or "")
    return int(found.group(1)) if found else None


def check_toolchain(args, workspace: Path, ledger: Ledger) -> int:
    """모델을 부르기 전에 컴파일할 수 있는 환경인지 본다.

    맞지 않는 JDK 로 돌리면 코드가 컴파일되지 않고, 그 실패가 모델의 산출물 탈락으로 기록된다. 한 run 에서
    네 회차를 전부 그렇게 태웠고 모델이 틀린 것은 하나도 없었다. 환경 문제는 모델을 부르기 전에 멈춘다.

    요구는 둘이다. 대상의 것은 --java-release 로 덮어쓸 수 있지만, 하네스 라이브러리의 것은 덮어쓸 수 없다.
    라이브러리가 쓰는 언어 기능이 낮은 릴리스에서 preview 이면 그 릴리스로는 빌드되지 않는다.
    """
    target = required_release(workspace, args.java_release)
    library = required_release(BENCH_CORE_DIR, None)
    actual = maven_jdk_major(args, workspace)
    ledger.append("toolchain", target_release=target, library_release=library, actual=actual,
                  java_home=args.java_home, java_release=args.java_release)
    if actual is None:
        print("JDK 점검을 건너뛴다. mvn 이 쓰는 JDK 를 읽지 못했다", file=sys.stderr)
        return 0
    print(f"JDK 점검: mvn 이 쓰는 JDK {actual}, 대상이 요구하는 릴리스 {target}, "
          f"bench-core 가 요구하는 릴리스 {library}")
    short = [(name, need) for name, need in (("대상", target), ("bench-core", library))
             if need is not None and actual < need]
    if not short:
        return 0
    highest = max(need for _, need in short)
    for name, need in short:
        print(f"{name} 은 릴리스 {need} 를 요구하는데 mvn 이 쓰는 JDK 는 {actual} 이다.", file=sys.stderr)
    print(f"  JDK {highest} 이상을 설치해 --java-home 으로 주어야 한다.\n"
          f"  --java-release 는 대상의 설정만 덮어쓴다. bench-core 가 쓰는 언어 기능은 그 값으로 낮출 수 없다.",
          file=sys.stderr)
    ledger.append("terminal", stage="toolchain", status="TOOLCHAIN_MISMATCH",
                  reason=f"jdk {actual} < {short}")
    return 2


def ensure_bench_core_installed(args, ledger: Ledger) -> None:
    """대상 사본이 참조하는 bench-core 를 로컬 저장소에 설치한다.

    설치를 빼먹으면 사본은 옛 jar 로 컴파일되고, 생성된 코드가 맞아도 컴파일 게이트에서 떨어진다. 첫 run 에서
    다섯 후보가 전부 그렇게 떨어졌다. 환경 문제가 산출물의 탈락으로 보이는 일이므로 runner 가 직접 막는다.
    """
    if args.skip_install:
        return
    mvn = shutil.which(args.mvn) or args.mvn
    goals = ["install", "-DskipTests"]
    if args.java_release:
        # 라이브러리와 대상이 같은 릴리스로 컴파일되어야 한다. 한쪽만 바꾸면 클래스 파일 버전이 어긋난다.
        # 릴리스만 바꾸고 install 하면 Maven 이 변경 없는 소스를 다시 컴파일하지 않아 옛 클래스가 그대로 묶인다.
        # 실제로 그렇게 자바 25 클래스가 든 jar 를 자바 17 javac 가 읽지 못해 대상 테스트가 전부 깨졌다.
        goals = ["clean"] + goals + [f"-Dmaven.compiler.release={args.java_release}"]
    result = run_command([mvn, "-B", "-ntp", "-q"] + goals, cwd=BENCH_CORE_DIR,
                         timeout=args.timeout, env=mvn_env(args))
    ledger.append("bench_core_install", returncode=result.returncode, java_release=args.java_release)
    if result.returncode != 0:
        raise SystemExit(f"bench-core 설치가 실패했다:\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}")
    mismatch = bench_core_class_mismatch(args)
    if mismatch:
        ledger.append("terminal", stage="bench_core", status="CLASS_VERSION_MISMATCH", reason=mismatch)
        raise SystemExit(f"설치된 bench-core 를 이 JDK 가 읽지 못한다: {mismatch}\n"
                         f"  이대로 돌리면 대상 테스트가 전부 컴파일되지 않고, 그 실패가 모델의 탈락으로 보인다.")


CLASS_MAJOR_BASE = 44  # 클래스 파일 major 44 가 자바 1.0 이다. 자바 N 은 N + 44 다.


def bench_core_class_mismatch(args) -> str | None:
    """설치된 jar 의 클래스 버전이 이 run 의 릴리스와 맞는지 본다. 맞으면 None 을 돌려준다.

    returncode 0 은 설치가 돌았다는 뜻일 뿐, 그 jar 가 이 JDK 로 읽히는지는 말해 주지 않는다. 읽히지 않으면
    대상 테스트가 전부 깨지고 그 실패가 모델의 산출물 탈락으로 기록된다. 그래서 버전을 직접 읽는다.
    """
    import struct
    import zipfile

    jar = next(iter(sorted(BENCH_CORE_DIR.glob("target/*.jar"))), None)
    if jar is None:
        return "설치가 돌았다고 하는데 bench-core 의 jar 가 없다"
    try:
        with zipfile.ZipFile(jar) as archive:
            names = [name for name in archive.namelist() if name.endswith(".class")]
            if not names:
                return None
            major = struct.unpack(">H", archive.read(names[0])[6:8])[0]
    except (OSError, zipfile.BadZipFile, struct.error):
        return None
    runtime = args.java_release or required_release(BENCH_CORE_DIR, None)
    if runtime is None or major <= runtime + CLASS_MAJOR_BASE:
        return None
    return (f"{jar.name} 의 클래스는 자바 {major - CLASS_MAJOR_BASE} 로 컴파일돼 있고 이 run 의 릴리스는 "
            f"{runtime} 이다")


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
    if args.java_release:
        # 대상 pom 을 고치지 않고 이 run 에만 릴리스를 바꾼다. 사본의 pom 은 측정 대상이므로 건드리지 않는다.
        command += [f"-Djava.version={args.java_release}",
                    f"-Dmaven.compiler.release={args.java_release}"]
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

    merged = merge_sessions(sessions)
    write_json(run_dir / "candidates.json", merged)
    ledger.append("merge", candidates=len(merged["candidates"]))
    for candidate in merged["candidates"]:
        print(f"  {candidate['id']} 일치 {candidate['agreement']}/{merged['sessions']} "
              f"{candidate['kind']} {candidate['path']}#{candidate['method']}")
    return merged


# ---------------------------------------------------------------- 단계 1.5 압축

def stage_compress(args, client, run_dir: Path, workspace: Path, ledger: Ledger, shared: dict,
                   merged: dict) -> dict:
    """후보를 불변식으로 묶고, 데이터 불변식이 없는 후보를 버린다. 정제가 없는 한 번짜리 단계다.

    통과 등급에 못 미친 묶음은 고치지 않고 폐기한다. 집합을 다루는 단계여서 하나를 버려도 남을 것이 남고,
    고칠 수 없는 판정을 고치라고 돌려보내면 불변식 문장만 다시 써서 등급을 올리는 쪽으로 응답하게 된다.
    """
    candidates = merged["candidates"]
    rubric = shared["compress_rubric"]
    out_path = run_dir / "compression.json"
    if out_path.exists():
        compression = read_json(out_path)
        ledger.append("reuse", stage="compress", path=str(out_path))
    else:
        compression = call_stage(client, "compress",
                                 {"CANDIDATES_JSON": candidates, "WORKSPACE_JSON": shared["workspace"]},
                                 out_path, out_path.with_suffix(".raw.txt"), args.model, ledger,
                                 SANDBOX_READ_ONLY, workspace)
        ledger.append("stage", stage="compress", groups=len(compression.get("groups", [])))

    violations = validate_output(compression, SCHEMA_BY_STAGE["compress"])["violations"]
    if not violations:
        violations = check_compression(compression, candidates)["violations"]
        for index, group in enumerate(compression.get("groups", [])):
            point = group.get("lead", f"groups[{index}]")
            violations += check_evidence(point, group.get("evidence", []), workspace)
            violations += check_evidence(point, group.get("exception_evidence", []), workspace)
        for index, item in enumerate(compression.get("pruned", [])):
            violations += check_location(item.get("candidate_id", f"pruned[{index}]"), "where",
                                         item.get("where", {}), workspace)
    ledger.append("gate", stage="compress", violations=violations)
    if violations:
        for item in violations:
            print(f"압축 게이트 위반 {item['rule']} {item['point']} {item['detail']}", file=sys.stderr)
        ledger.append("terminal", stage="compress", status="COMPRESSION_FAILED", reason="gate")
        raise SystemExit("압축이 게이트를 지나지 못했다. 원장을 보라.")

    eval_path = run_dir / "compress_eval.json"
    if eval_path.exists():
        evaluation = read_json(eval_path)
        ledger.append("reuse", stage="compress_eval", path=str(eval_path))
    else:
        evaluation = call_stage(client, "compress_eval",
                                {"COMPRESSION_JSON": compression, "WORKSPACE_JSON": shared["workspace"],
                                 "RUBRIC_JSON": rubric},
                                eval_path, eval_path.with_suffix(".raw.txt"), args.model, ledger,
                                SANDBOX_READ_ONLY, workspace)
        ledger.append("stage", stage="compress_eval", items=len(evaluation.get("items", [])))

    problems = validate_output(evaluation, SCHEMA_BY_STAGE["compress_eval"])["violations"]
    problems += check_scores_in_basis(evaluation)["violations"]
    if problems:
        ledger.append("schema", stage="compress_eval", violations=problems)
        raise SystemExit("압축 채점이 돌지 못했다. 원장을 보라.")

    survivors, dropped = compress_survivors(compression, evaluation, rubric)
    base = {c["id"]: c for c in candidates}
    confirmed = [confirmed_candidate(base[group["lead"]], group) for group in survivors]

    selected = apply_cap(merged, confirmed, args.candidate_cap)
    record = {"sessions": merged["sessions"], "received": len(candidates),
              "groups": len(compression["groups"]), "pruned": compression["pruned"],
              "dropped": dropped, "selected": [c["id"] for c in selected["candidates"]],
              "cut": [c["id"] for c in selected["cut"]], "candidates": selected["candidates"]}
    write_json(run_dir / "selected.json", record)
    ledger.append("verdict", stage="compress", received=len(candidates), groups=len(compression["groups"]),
                  pruned=len(compression["pruned"]), dropped=[d["lead"] for d in dropped],
                  selected=record["selected"], cut=record["cut"])

    print(f"압축: 후보 {len(candidates)}개 가운데 묶음 {len(compression['groups'])}개, "
          f"폐기 {len(compression['pruned'])}개, 채점 탈락 {len(dropped)}개")
    for item in compression["pruned"]:
        print(f"  폐기 {item['candidate_id']}: {item['reason'][:70]}")
    for item in dropped:
        print(f"  채점 탈락 {item['lead']}: {item['detail']}")
    for candidate in selected["candidates"]:
        print(f"  측정 {candidate['id']} 일치 {candidate['agreement']}/{merged['sessions']} "
              f"{candidate['kind']} {candidate['path']}#{candidate['method']}")
    for candidate in selected["cut"]:
        print(f"  상한에 밀림 {candidate['id']} {candidate['path']}#{candidate['method']}")
    if not selected["candidates"]:
        raise SystemExit("압축을 지난 후보가 없다. 측정할 불변식이 없다는 뜻이다.")
    return record


def compress_survivors(compression: dict, evaluation: dict, rubric: dict) -> tuple[list[dict], list[dict]]:
    """통과 등급을 넘은 묶음과, 떨어진 묶음의 이유를 가른다. 떨어진 묶음은 고치지 않고 버린다."""
    floor = int(next(a for a in rubric["axes"] if a["id"] == "invariant_meaning")["floor"])
    scored = {item["id"]: item for item in evaluation.get("items", [])}
    survivors: list[dict] = []
    dropped: list[dict] = []
    for group in compression["groups"]:
        lead = group["lead"]
        item = scored.get(lead)
        if item is None:
            dropped.append({"lead": lead, "why": "unscored", "detail": "채점이 이 묶음을 판정하지 않았다"})
        elif item.get("unreadable"):
            dropped.append({"lead": lead, "why": "unmeasured", "detail": f"열지 못한 파일 {item['unreadable']}"})
        else:
            box = int(item["axes"]["invariant_meaning"]["box"])
            if box < floor:
                dropped.append({"lead": lead, "why": "below_floor",
                                "detail": f"등급 {box}, 통과 등급 {floor}"})
            else:
                survivors.append(group)
    return survivors, dropped


def confirmed_candidate(candidate: dict, group: dict) -> dict:
    """픽스처 단계가 받을 후보에 확정된 불변식을 얹는다. 픽스처는 이 문장을 다시 쓰지 않고 그대로 옮긴다."""
    merged = dict(candidate)
    merged["members"] = group["members"]
    merged["invariant"] = group["invariant"]
    merged["identifying_columns"] = group["identifying_columns"]
    merged["lock_key"] = group["lock_key"]
    merged["invariant_evidence"] = group["evidence"]
    if group.get("exception"):
        merged["exception"] = group["exception"]
        merged["exception_evidence"] = group.get("exception_evidence", [])
    return merged


# ---------------------------------------------------------------- 단계 2 픽스처

def same_sentence(left: str, right: str) -> bool:
    """두 문장이 같은 문장인지 본다. 공백의 개수와 줄바꿈만 다른 것은 같은 문장으로 센다.

    글자 그대로 맞추라고 하면 뒤에 붙은 공백 하나로 산출물이 떨어진다. 그것은 게이트가 틀린 것이다.
    """
    return " ".join(str(left).split()) == " ".join(str(right).split())


def check_confirmed(spec: dict, candidate: dict, cid: str) -> list[dict]:
    """압축이 확정한 불변식과 위치를 명세가 그대로 옮겼는지 본다.

    이 게이트가 없으면 픽스처가 받은 자리를 측정하지 않고 다른 자리의 불변식으로 갈아탈 수 있다. 그렇게 닫히면
    리포트의 측정 대상과 실제로 잰 구간이 어긋나고, 읽는 사람은 두 자료를 맞댈 수 없다. 확정된 문장은 판단이
    아니라 입력이므로 대조로 갈린다.
    """
    violations: list[dict] = []
    if not candidate.get("invariant"):
        return violations
    if same_sentence(spec.get("invariant", ""), candidate["invariant"]) is False:
        violations.append(violation("invariant_drift", cid, "spec.invariant",
                                    "확정된 불변식과 다르다. 받은 문장을 그대로 옮긴다"))
    target = spec.get("target", {})
    same_path = str(target.get("path", "")).replace("\\", "/") == str(candidate["path"]).replace("\\", "/")
    if not same_path:
        violations.append(violation("target_moved", cid, "spec.target.path",
                                    f"확정된 자리가 아니다. 받은 자리는 {candidate['path']}"))
    key = columns_of(spec.get("lock_key", ""))
    missing = [column for column in columns_of(candidate.get("identifying_columns", "")) if column not in key]
    if missing:
        violations.append(violation("key_misses_columns", cid, "spec.lock_key",
                                    f"확정된 식별 열 가운데 락 키에 없는 것: {', '.join(missing)}"))
    for index, item in enumerate(spec.get("out_of_scope", [])):
        if (str(item.get("path", "")).replace("\\", "/") == str(target.get("path", "")).replace("\\", "/")
                and list(item.get("lines", [])) == list(target.get("lines", []))):
            violations.append(violation("target_in_out_of_scope", cid, f"spec.out_of_scope[{index}]",
                                        "측정할 자리를 범위 밖으로 적었다"))
    return violations


def fixture_file_gates(output: dict, workspace: Path, cid: str, expected: list[str],
                       candidate: dict | None = None) -> list[dict]:
    """스키마를 지난 산출에 대해 파일 위치·인용·파일 실존과 쓰기 범위를 본다."""
    spec = output["spec"]
    violations = check_confirmed(spec, candidate or {}, cid)
    violations += check_location(cid, "spec.target", spec["target"], workspace)
    violations += check_evidence(cid, spec.get("evidence", []), workspace)
    for index, item in enumerate(spec.get("out_of_scope", [])):
        violations += check_location(cid, f"spec.out_of_scope[{index}]", item, workspace)
    # 구간 모양 축이 보는 자리. 신고한 잠금 위치가 실재하는지는 대조로 갈리므로 축이 아니라 게이트다.
    section = spec.get("lock_section") or {}
    for index, item in enumerate(section.get("acquisitions", [])):
        violations += check_location(cid, f"spec.lock_section.acquisitions[{index}]", item, workspace)
    for index, item in enumerate(section.get("reversed_order_paths", [])):
        violations += check_location(cid, f"spec.lock_section.reversed_order_paths[{index}]", item, workspace)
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
    # 등가성 축이 보는 자리. 출처가 대상이든 하네스든, 전략이 더 하는 일은 신고해야 비교가 성립한다.
    for strategy, entry in sorted(sources.items()):
        if not str(entry.get("extra_work", "")).strip():
            violations.append(violation("extra_work_absent", cid, f"spec.variant_sources/{strategy}",
                                        "이 전략이 invoke 와 비교해 더 하는 일을 적어야 한다. 없으면 '없음'이라고 적는다"))
        elif str(entry.get("extra_work", "")).strip() != "없음" and not str(entry.get("extra_work_metric", "")).strip():
            violations.append(violation("extra_work_metric_absent", cid, f"spec.variant_sources/{strategy}",
                                        "더 하는 일이 있다고 적었으면 그것이 어느 지표에 섞이는지도 적는다"))
    if impls and not any(e.get("origin") == "harness" for e in sources.values()):
        violations.append(violation("variant_impl_unclaimed", cid, impls[0],
                                    "variant_impl 파일이 있는데 어느 전략도 하네스 출처로 적혀 있지 않다"))
    return violations


def mvn_gate_violations(args, workspace: Path, run_dir: Path, cid: str, iteration: int,
                        test_class: str, grid: dict, expected: list[str],
                        laid: list[str] | None = None) -> tuple[list[dict], list[dict], str]:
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
        "bench.rates": ",".join(str(r) for r in grid["arrival_rates"]),
        "bench.groups": ",".join(str(g) for g in grid["group_sizes"]),
        "bench.sendForMs": str(int(grid["send_for_s"] * 1000)),
        "bench.maxInFlight": str(grid["max_in_flight"]),
        "bench.expect": ",".join(expected),
    }
    result = run_mvn(args, workspace, props, test_class, log_path)
    if not out_json.exists():
        tail = "\n".join(result.stdout.splitlines()[-40:])
        rule, verdict, detail = classify_build_failure(result.stdout, laid)
        return ([violation(rule, cid, test_class, f"{detail} 로그 꼬리:\n{tail}", verdict=verdict)],
                [], "UNMEASURED")
    gates = read_json(out_json).get("gates", [])
    return _gate_violations(gates, cid, test_class)


# 컴파일 오류가 난 파일의 경로를 뽑는다.
COMPILE_ERROR_RE = re.compile(r"^\[ERROR\]\s+/?(?P<path>[A-Za-z]:[\\/].*?\.java):\[\d+,\d+\]", re.MULTILINE)


def classify_build_failure(stdout: str, laid: list[str] | None = None) -> tuple[str, str, str]:
    """빌드가 왜 깨졌는지를 모델의 잘못과 환경의 문제로 가른다.

    기준은 이 회차에 모델이 실제로 쓴 파일 목록이다. 쓰기 범위라는 경로 접두사로 가르면, 대상에 원래 있던
    테스트가 깨진 경우까지 모델의 잘못이 된다. 실제로 그렇게 라이브러리 클래스 버전 문제가 모델의 컴파일 위반으로
    기록됐다. 모델이 쓰지 않은 파일이 깨졌으면 고칠 루프가 없으므로 판정 불가로 가른다.
    """
    if "COMPILATION ERROR" not in stdout:
        return "unmeasured", "unmeasured", "게이트 JSON 이 나오지 않았다."
    broken = sorted({m.group("path").replace("\\", "/") for m in COMPILE_ERROR_RE.finditer(stdout)})
    written = [path.replace("\\", "/") for path in (laid or [])]
    not_mine = [path for path in broken if not any(path.endswith(one) for one in written)]
    if not_mine:
        names = ", ".join(path.rsplit("/", 1)[-1] for path in not_mine[:4])
        return ("unmeasured", "unmeasured",
                f"이 회차에 쓰지 않은 파일이 컴파일되지 않았다. 모델이 고칠 수 없는 원인이다: {names}.")
    return "compile", "violation", "컴파일이 깨졌다."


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
            violations = fixture_file_gates(output, workspace, cid, shared["expected_strategies"], candidate)
            violations += outside_write_scope(laid, cid)
        gates: list[dict] = []
        status = "FAIL"
        if not violations:
            violations, gates, status = mvn_gate_violations(args, workspace, run_dir, cid, iteration,
                                                            output["test_class"], grid,
                                                            shared["expected_strategies"], laid)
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
                print(f"{cid}: 게이트 통과, 모든 축이 통과 등급 이상 (iteration {iteration})")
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
        "bench.rates": ",".join(str(r) for r in grid["arrival_rates"]),
        "bench.groups": ",".join(str(g) for g in grid["group_sizes"]),
        "bench.maxInFlight": str(grid["max_in_flight"]),
        "bench.sendForMs": str(int(grid["send_for_s"] * 1000)),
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
                key = (str(ref["strategy"]), int(ref["arrival_rate"]), int(ref["group_size"]))
            except (KeyError, TypeError, ValueError):
                continue
            cell = cells.get(key)
            metric = ref.get("metric")
            if cell is None or metric not in METRICS or metric_value(cell, metric) is None:
                continue
            if metric in cell.get("latency_ms", {}).get("insufficient", []):
                continue
            kept.append({"strategy": ref["strategy"], "arrival_rate": ref["arrival_rate"],
                         "group_size": ref["group_size"], "metric": metric})
        if kept:
            out.append({"claim_id": item["claim_id"], "cells": kept})
    return out


def available_cells_block(scorecard: dict) -> list[dict]:
    """전략마다 값이 있는 조건의 좌표 목록. `range_covered` 축이 범위를 읽을 때 대조하는 자료다.

    수치는 넘기지 않는다. 채점자는 스코어카드를 함께 받으므로 값은 거기서 읽는다. 여기서 주는 것은
    "그 전략의 조건이 전부 몇 개이고 어디인가" 뿐이다.
    """
    out: list[dict] = []
    for cell in scorecard.get("cells", []):
        ref = cell.get("cell") or {}
        out.append({"strategy": ref.get("strategy"), "arrival_rate": ref.get("arrival_rate"),
                    "group_size": ref.get("group_size"),
                    "unstable": sorted(cell.get("latency_ms", {}).get("spread_exceeded", []))})
    return out


def interpretation_weak_axes(evaluation: dict, rubric: dict, analysis: dict) -> tuple[list[dict], list[dict]]:
    """통과 등급에 못 미친 축을 두 층위로 가른다. 고쳐야 할 것과 버릴 것을 돌려준다.

    주장 층위의 미달은 권장이 그 주장에 기대는지에 따라 갈린다. 기대지 않으면 버리고 기록한다. 고치라고
    돌려보내지 않는다. 이 단계는 시험이 아니라 사람이 읽을 자료를 만드는 일이고, 문장 하나가 모자라서
    권장과 어긋남과 한계를 전부 버리면 가장 값진 산출을 그 문장 하나와 함께 잃는다.
    """
    by_id = {axis["id"]: axis for axis in rubric["axes"]}
    leaned_on = set((analysis.get("recommendation") or {}).get("based_on") or [])
    leaned_on |= set((analysis.get("divergence") or {}).get("based_on") or [])

    weak: list[dict] = []
    dropped: list[dict] = []
    for item in evaluation.get("claims", []):
        cid = item.get("claim_id")
        short = [(name, box) for name, box in item.get("axes", {}).items()
                 if int(box["box"]) < int(by_id[name]["floor"])]
        if not short:
            continue
        if cid in leaned_on:
            for name, _ in short:
                axis = by_id[name]
                weak.append({"axis": name, "layer": "claim", "claim": cid, "measures": axis["measures"],
                             "floor": axis["floor"], "boxes": axis["boxes"]})
        else:
            dropped.append({"claim_id": cid, "axes": [name for name, _ in short],
                            "why": "통과 등급 미달이고 권장이 이 주장에 기대지 않는다"})

    for axis in rubric["axes"]:
        if axis.get("layer") != "document":
            continue
        if int(evaluation.get(axis["id"], {}).get("box", 0)) < int(axis["floor"]):
            weak.append({"axis": axis["id"], "layer": "document", "measures": axis["measures"],
                         "floor": axis["floor"], "boxes": axis["boxes"]})
    return weak, dropped


def prune_claims(analysis: dict, dropped: list[dict]) -> dict:
    """버린 주장을 산출에서 뺀다. 리포트에는 이유와 함께 남는다."""
    if not dropped:
        return analysis
    gone = {d["claim_id"] for d in dropped}
    pruned = dict(analysis)
    pruned["claims"] = [c for c in analysis.get("claims", []) if c.get("id") not in gone]
    return pruned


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
        available = available_cells_block(scorecard)

        eval_path = run_dir / f"{cid}.eval.i{iteration}.json"
        if eval_path.exists():
            evaluation = read_json(eval_path)
        else:
            evaluation = call_stage(client, "eval", {"SCORECARD_JSON": compact, "CLAIMS_JSON": output,
                                                     "COUNTER_CELLS_JSON": counter,
                                                     "AVAILABLE_CELLS_JSON": available,
                                                     "RUBRIC_JSON": rubric},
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
        weak, dropped = interpretation_weak_axes(evaluation, rubric, output)
        ledger.append("verdict", stage="eval", candidate=cid, iteration=iteration,
                      weak=[w["axis"] for w in weak], dropped=[d["claim_id"] for d in dropped])
        if dropped:
            for item in dropped:
                print(f"  주장 {item['claim_id']} 을 버린다. {item['axes']} 가 통과 등급 미달이고 권장이 기대지 않는다")
        if not weak:
            previous = prune_claims(output, dropped)
            print(f"{cid}: 해석 READY (iteration {iteration})"
                  + (f", 버린 주장 {len(dropped)}개" if dropped else ""))
            return finish("READY", iteration, eval=evaluation, counter=counter, dropped=dropped)
        shortfall = [f"{w['axis']}({w['claim']})" if w.get("claim") else w["axis"] for w in weak]
        print(f"{cid}: 해석 iteration {iteration} 통과 등급 미달 {shortfall} → "
              f"{'정제' if iteration <= INTERPRET_REFINE_CAP else '상한 초과'}")

    ledger.append("terminal", candidate=cid, status="INTERPRETATION_FAILED", reason="refine_cap")
    return finish("INTERPRETATION_FAILED", INTERPRET_REFINE_CAP + 1, violations=violations,
                  weak=[w["axis"] for w in weak])


# ---------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workspace", required=True, help="대상 워크스페이스. 읽기만 한다")
    parser.add_argument("--run-id", help="이어서 돌릴 run 폴더 이름")
    parser.add_argument("--stage", choices=["discover", "compress", "fixture", "grid", "interpret"],
                        help="여기까지만 돌린다")
    parser.add_argument("--provider", default="claude")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=int, default=1800, help="모델 호출과 게이트 mvn 한 번의 상한, 초")
    # 한 후보의 격자 하나에 걸리는 상한이다. 후보가 여럿이면 그만큼 곱해진다. 반복 2회의 48칸 격자가 2시간을
    # 넘긴 적이 있어 4시간으로 둔다. 상한에 걸리면 벤치마크가 스코어카드를 쓰기 전에 죽으므로 그 후보의 측정은
    # 버려진다. 측정을 줄이려면 --rates 나 --groups 나 --send-for 나 --runs 를 줄인다.
    parser.add_argument("--grid-timeout", type=int, default=14400, help="격자 mvn 한 번의 상한, 초. 기본 4시간")
    parser.add_argument("--candidate-cap", type=int, default=5,
                        help="압축을 지난 묶음 가운데 픽스처까지 가는 개수")
    parser.add_argument("--rates", default="10,100,1000",
                        help="초당 요청 수. 설정에 박아 두는 부하 축이고 모델이 정하지 않는다")
    parser.add_argument("--groups", default="1,2,10,30",
                        help="한 자리를 함께 노리는 요청 수. 수요가 한곳에 얼마나 쏠리는가")
    parser.add_argument("--max-in-flight", type=int, default=256,
                        help="동시에 떠 있도록 허용하는 요청 수의 상한")
    parser.add_argument("--send-for", type=int, default=20,
                        help="조건마다 요청을 보내는 시간, 초. 보내는 건수는 속도에 따라 달라진다")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--budget-ms", type=int, help="지연 예산. 없으면 프로필의 latency_budget_ms, 그것도 없으면 200")
    parser.add_argument("--profile", help="트래픽 프로필 JSON. 없으면 조건부 권장을 낸다")
    parser.add_argument("--java-home", default=os.environ.get("JAVA_HOME"))
    parser.add_argument("--java-release", type=int,
                        help="이 run 에서만 쓸 자바 릴리스. 대상 pom 의 설정을 덮어쓴다. "
                             "측정 환경이 대상 설정과 달라지므로 기록에 남는다")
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

    compress_rubric = yaml.safe_load((RUBRICS_DIR / "compress.rubric.yaml").read_text(encoding="utf-8"))
    fixture_rubric = yaml.safe_load((RUBRICS_DIR / "fixture.rubric.yaml").read_text(encoding="utf-8"))
    interpretation_rubric = yaml.safe_load((RUBRICS_DIR / "interpretation.rubric.yaml").read_text(encoding="utf-8"))
    drift = check_axis_sync(compress_rubric, SCHEMA_BY_STAGE["compress_eval"])["violations"]
    drift += check_axis_sync(fixture_rubric, SCHEMA_BY_STAGE["fixture_eval"])["violations"]
    drift += check_axis_sync_layered(interpretation_rubric, SCHEMA_BY_STAGE["eval"])["violations"]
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
        "compress_rubric": compress_rubric,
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
        print(f"압축 루브릭 축 {[a['id'] for a in compress_rubric['axes']]}")
        print(f"픽스처 루브릭 축 {[a['id'] for a in fixture_rubric['axes']]}")
        print(f"해석 루브릭 축 {[a['id'] for a in interpretation_rubric['axes']]}")
        print(f"프로필 {'있음' if profile else '없음. 조건부 권장을 낸다'}")
        return 0

    mismatch = check_toolchain(args, workspace, ledger)
    if mismatch:
        return mismatch
    ensure_bench_core_installed(args, ledger)
    client = create_client(args.provider, project_dir=workspace, timeout_seconds=args.timeout)

    try:
        merged = stage_discover(args, client, run_dir, workspace, ledger, shared)
        if args.stage == "discover":
            return 0

        selected = stage_compress(args, client, run_dir, workspace, ledger, shared, merged)
        if args.stage == "compress":
            return 0

        fixtures = [stage_fixture(args, client, run_dir, workspace, ledger, shared, candidate)
                    for candidate in selected["candidates"]]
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
