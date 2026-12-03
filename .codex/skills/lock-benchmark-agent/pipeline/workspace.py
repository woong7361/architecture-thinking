"""대상 사본을 만들고 기준선을 찍고 얹힌 것을 걷어낸다.

왜 하네스가 이 일을 직접 하는가. 모델이 되돌림을 돌리면 되돌림이 실제로 일어났는지를 모델이 정한다. 실패한
패치를 "정리"해서 실패를 가릴 길도 열린다. 트리가 깨끗한지는 `git status --porcelain` 이 비었는지로 갈리는
사실이므로 코드가 본다.

**신고가 아니라 실제를 본다.** 모델이 어느 파일을 썼다고 적어도 그 목록을 믿지 않는다. 얹기 전과 후의 변경
집합을 비교해 실제로 움직인 것을 구한다. 가렸다고 선언하고 남아 있으면 기록이 그만큼 거짓인 것과 같은 이유다.

손으로 돌려 볼 때.

    python pipeline/workspace.py --workspace <경로> --run-id <id>   # 사본과 기준선을 만든다
    python pipeline/workspace.py --run-id <id> --status             # 기준선 대비 무엇이 얹혔는지
    python pipeline/workspace.py --run-id <id> --diff               # 그 차이를 diff 로
    python pipeline/workspace.py --run-id <id> --revert-all         # 전부 기준선으로
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent
SKILL_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

from stages.scripts.textio import harden_stream, run_command  # noqa: E402

for stream in (sys.stdout, sys.stderr):
    harden_stream(stream)

RUNS_DIR = SKILL_ROOT / "runs"
BENCH_CORE_VERSION = "0.1.0"
BASELINE_MESSAGE = "baseline: 대상 사본. 하네스가 아무것도 얹지 않은 상태"

# 사본에서 늘 빼는 것. 빌드 산출물과 대상의 git 이력이다. 대상의 이력을 가져오면 기준선이 그 이력 위에 얹힌다.
ALWAYS_EXCLUDE = ("target", ".git", "node_modules", ".idea", "bench-out", "*.class", "*.log")

BENCH_CORE_DEPENDENCY = f"""        <dependency>
            <groupId>com.thinking.bench</groupId>
            <artifactId>bench-core</artifactId>
            <version>{BENCH_CORE_VERSION}</version>
            <scope>test</scope>
        </dependency>
"""

# 커밋 아이덴티티를 명령마다 준다. 사용자의 전역 설정을 읽지도 고치지도 않는다.
IDENTITY = ("-c", "user.name=lock-benchmark-agent", "-c", "user.email=noreply@localhost",
            "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false")


def git(workspace: Path, *args: str, check: bool = True):
    result = run_command(["git", *IDENTITY, *args], cwd=workspace)
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 가 실패했다 ({result.returncode})\n"
                           f"{result.stdout}\n{result.stderr}")
    return result


def ensure_bench_dependency(pom: Path) -> bool:
    """사본의 pom 에 bench-core 테스트 의존성이 없으면 넣는다. 넣었으면 참.

    기준선을 찍기 전에 넣는다. 뒤에 넣으면 이 수정이 "하네스가 얹은 것"으로 세어진다.
    """
    text = pom.read_text(encoding="utf-8")
    if "<artifactId>bench-core</artifactId>" in text:
        return False
    marker = "</dependencies>"
    index = text.find(marker)
    if index < 0:
        raise RuntimeError(f"pom 에 </dependencies> 가 없다: {pom}")
    pom.write_text(text[:index] + BENCH_CORE_DEPENDENCY + text[index:], encoding="utf-8")
    return True


def prepare(source: Path, run_dir: Path, exclude: list[str] | None = None) -> tuple[Path, dict]:
    """대상을 run 폴더 아래로 복사하고 기준선 커밋을 찍는다. 원본은 읽기만 한다.

    이미 준비돼 있으면 그대로 쓴다. 다시 복사하면 얹힌 것이 사라져 이어 돌리기가 깨진다.

    `exclude` 는 사본에서 빼는 이름 패턴이다. 같은 자리를 먼저 감싼 픽스처가 사본에 있으면 생성기가 그것을
    베끼는 것이 가장 싼 경로가 되므로, 생성 능력을 보려면 가려야 한다. 가린다고 한 파일이 남아 있으면 멈춘다.
    """
    workspace = run_dir / "workspace"
    report = {"workspace": str(workspace), "excluded": list(exclude or [])}
    if (workspace / ".git").exists():
        report["reused"] = True
        report["baseline"] = baseline(workspace)
        # 이어 돌릴 때도 무시 목록을 다시 적는다. 앞 run 이 이 목록 없이 만든 사본을 이어받을 수 있다.
        report["ignored"] = write_exclude(workspace)
        return workspace, report

    if workspace.exists():
        # git 없이 복사만 된 사본이 있으면 기준선을 찍을 수 없다. 지우고 다시 만든다.
        shutil.rmtree(workspace)
    shutil.copytree(source, workspace, ignore=shutil.ignore_patterns(*ALWAYS_EXCLUDE, *(exclude or [])))

    if exclude:
        remaining = [p.relative_to(workspace).as_posix() for p in workspace.rglob("*")
                     if any(p.match(pattern) for pattern in exclude)]
        report["still_present"] = remaining
        if remaining:
            raise RuntimeError(f"가린다고 한 파일이 사본에 남아 있다: {remaining}")

    pom = workspace / "pom.xml"
    if pom.exists():
        report["bench_dependency_added"] = ensure_bench_dependency(pom)

    git(workspace, "init", "-b", "main")
    report["ignored"] = write_exclude(workspace)
    git(workspace, "add", "-A")
    git(workspace, "commit", "-m", BASELINE_MESSAGE, "--no-verify")
    report["reused"] = False
    report["baseline"] = baseline(workspace)
    report["files"] = len(git(workspace, "ls-files").stdout.splitlines())
    return workspace, report


# 빌드가 쓰는 자리. 기준선 대비 변경에서 뺀다.
#
# 복사에서 빼는 것만으로는 모자랐다. mvn 이 사본에서 돌면 이 자리들이 새로 생기고, 그러면 빌드 산출물이
# "하네스가 얹은 것"으로 세어져 쓰기 범위 게이트가 멀쩡한 픽스처를 떨어뜨린다. 실제로 그렇게 위반 60건과
# 101건이 나왔다. 대상의 `.gitignore` 를 고치지 않고 사본의 `.git/info/exclude` 에 적는다.
BUILD_PATHS = ("/target/", "/build/", "*.class", "/bench-out/", "*.log", "/.gradle/", "/node_modules/")


def write_exclude(workspace: Path) -> list[str]:
    """빌드가 쓰는 자리를 사본 저장소에서만 무시하게 적는다. 대상의 무시 목록은 건드리지 않는다."""
    path = workspace / ".git" / "info" / "exclude"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "# 하네스가 적는다. 빌드 산출물을 기준선 대비 변경으로 세지 않는다.\n"
    path.write_text(body + "\n".join(BUILD_PATHS) + "\n", encoding="utf-8")
    return list(BUILD_PATHS)


def baseline(workspace: Path) -> str:
    """기준선 커밋의 해시. 사본의 첫 커밋이고 하네스가 아무것도 얹지 않은 상태다."""
    return git(workspace, "rev-list", "--max-parents=0", "HEAD").stdout.strip().splitlines()[0]


def changes(workspace: Path) -> list[dict]:
    """기준선 대비 변경 목록. `[{"status": "??", "path": "..."}]` 이고 깨끗하면 빈 목록이다."""
    out = git(workspace, "status", "--porcelain", "-uall").stdout
    items = []
    for line in out.splitlines():
        if not line.strip():
            continue
        items.append({"status": line[:2], "path": line[3:].strip().strip('"')})
    return items


def is_clean(workspace: Path) -> bool:
    return not changes(workspace)


def paths_of(items: list[dict]) -> set[str]:
    return {item["path"] for item in items}


def added_since(workspace: Path, before: set[str]) -> list[str]:
    """얹기 전 변경 집합과 비교해 새로 움직인 경로. 모델의 신고를 믿지 않고 실제를 본다."""
    return sorted(paths_of(changes(workspace)) - before)


def revert(workspace: Path, paths: list[str]) -> list[str]:
    """그 경로들만 기준선으로 되돌린다. 되돌린 경로를 돌려준다.

    추적 파일은 기준선 내용으로 덮고, 미추적 파일은 지운다. 기준선에 있던 다른 파일은 건드리지 않는다.
    """
    if not paths:
        return []
    tracked = set(git(workspace, "ls-files").stdout.splitlines())
    reverted = []
    for path in paths:
        if path in tracked:
            git(workspace, "checkout", "--", path)
        else:
            target = workspace / path
            if target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)
        reverted.append(path)
    # 미추적 파일을 지우고 남은 빈 디렉터리를 치운다. 추적 파일이 있는 디렉터리는 건드리지 않는다.
    git(workspace, "clean", "-fdq")
    return reverted


def revert_all(workspace: Path) -> list[str]:
    """전부 기준선으로 되돌린다."""
    before = sorted(paths_of(changes(workspace)))
    git(workspace, "checkout", "--", ".")
    git(workspace, "clean", "-fdq")
    return before


def diff(workspace: Path, paths: list[str] | None = None) -> str:
    """기준선 대비 diff. 미추적 파일도 포함한다.

    포함하는 이유가 있다. 패치는 대상을 고치는 것이 아니라 형제 클래스를 더하는 모양이라 거의 전부 새 파일이다.
    새 파일을 빼면 diff 가 비어 보인다.
    """
    args = ["diff", "HEAD", "--"]
    if paths:
        args += paths
    tracked = git(workspace, *args).stdout
    untracked = [item["path"] for item in changes(workspace)
                 if item["status"] == "??" and (not paths or item["path"] in paths)]
    parts = [tracked] if tracked.strip() else []
    for path in untracked:
        body = (workspace / path).read_text(encoding="utf-8", errors="replace")
        parts.append(f"--- /dev/null\n+++ b/{path}\n" + "".join(f"+{line}\n" for line in body.splitlines()))
    return "\n".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--workspace", help="대상 경로. 사본을 새로 만들 때 필요하다")
    parser.add_argument("--exclude", action="append")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--diff", action="store_true")
    parser.add_argument("--revert-all", action="store_true")
    args = parser.parse_args()

    run_dir = RUNS_DIR / args.run_id
    copy = run_dir / "workspace"

    if args.workspace:
        run_dir.mkdir(parents=True, exist_ok=True)
        copy, report = prepare(Path(args.workspace).resolve(), run_dir, args.exclude)
        for key, value in report.items():
            print(f"{key}: {value}")
        return 0

    if not (copy / ".git").exists():
        print(f"준비된 사본이 없다: {copy}", file=sys.stderr)
        return 2
    if args.status:
        print(f"baseline: {baseline(copy)}")
        items = changes(copy)
        print(f"기준선 대비 {len(items)}개 변경" if items else "기준선과 같다")
        for item in items:
            print(f"  {item['status']}  {item['path']}")
    if args.diff:
        print(diff(copy))
    if args.revert_all:
        reverted = revert_all(copy)
        print(f"{len(reverted)}개를 기준선으로 되돌렸다")
        for path in reverted:
            print(f"  {path}")
        print("깨끗함" if is_clean(copy) else "아직 더럽다")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
