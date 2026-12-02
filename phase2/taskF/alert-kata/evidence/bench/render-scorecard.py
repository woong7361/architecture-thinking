"""스코어카드 JSON 하나를 리포트의 스코어카드 절 형식으로 마크다운에 옮긴다.

하네스의 report.py 가 가진 렌더러를 그대로 부른다. 표를 두 자리에서 따로 만들지 않기 위해서다.

    python evidence/bench/render-scorecard.py evidence/bench/scorecard-<시각>.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_PIPELINE = HERE.parents[4] / ".codex" / "skills" / "lock-benchmark-agent" / "pipeline"
sys.path.insert(0, str(SKILL_PIPELINE))

import report  # noqa: E402

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    source = Path(sys.argv[1])
    scorecard = json.loads(source.read_text(encoding="utf-8"))
    lines = [f"# 스코어카드 `{source.name}`", ""]
    env = scorecard.get("environment") or {}
    if env:
        lines.append("환경: " + ", ".join(f"{k}={v}" for k, v in env.items()))
        lines.append("")
    gates = scorecard.get("gates") or []
    if gates:
        lines.append("| 게이트 | 결과 | 상세 |")
        lines.append("| --- | --- | --- |")
        for g in gates:
            lines.append(f"| {g['gate']} | {g['status']} | {g['detail']} |")
        lines.append("")
    lines += report.section_scorecard(scorecard)
    out = source.with_suffix(".md")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{out} ({len(lines)}줄)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
