"""좌표와 인용을 워크스페이스 사본에 대고 검증한다.

모델이 낸 후보와 명세는 파일과 줄과 인용문을 적는다. 그 셋이 실재하는지는 판단이 아니라 사실이므로
게이트가 본다. 인용이 그 자리를 올바로 설명하는지는 루브릭이 본다.

줄 끝은 LF 로 정규화하고 오른쪽 공백을 뗀다. 그러지 않으면 사본을 어디서 받았는지에 따라 멀쩡한 인용이
탈락한다. `source-evidence-agent/pipeline/gates/citation.py` 의 `normalize` 와 같다.
"""

from __future__ import annotations

from pathlib import Path

MAX_QUOTE_LINES = 40


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n"))


def violation(rule: str, point: str, where: str, detail: str, verdict: str = "violation") -> dict:
    return {"rule": rule, "point": point, "where": where, "detail": detail, "verdict": verdict}


def _resolve(workspace: Path, rel: str) -> Path | None:
    """워크스페이스 밖을 가리키는 경로는 받지 않는다."""
    if not rel or rel.startswith(("/", "\\")) or ".." in Path(rel).parts or ":" in rel:
        return None
    return workspace / rel


def _read_lines(target: Path) -> list[str]:
    return normalize(target.read_text(encoding="utf-8", errors="replace")).split("\n")


def check_location(point: str, where: str, location: dict, workspace: Path) -> list[dict]:
    """`{path, lines:[start, end]}` 가 실재하는지 본다. 인용은 보지 않는다."""
    rel = str(location.get("path", "")).strip()
    target = _resolve(workspace, rel)
    if target is None:
        return [violation("coordinate_absent", point, where, f"경로가 비었거나 워크스페이스 밖이다: {rel!r}")]
    if not target.is_file():
        return [violation("coordinate_absent", point, where, f"파일이 없다: {rel}")]
    lines = location.get("lines") or []
    if len(lines) != 2:
        return [violation("coordinate_absent", point, where, "lines 는 [시작, 끝] 두 정수여야 한다")]
    total = len(_read_lines(target))
    start, end = int(lines[0]), int(lines[1])
    if start < 1 or end > total or end < start:
        return [violation("coordinate_absent", point, where,
                          f"줄 번호가 파일 범위를 넘거나 거꾸로다. 파일은 {total}줄이다: {start}-{end}")]
    if end - start + 1 > MAX_QUOTE_LINES:
        return [violation("coordinate_absent", point, where,
                          f"구간이 {MAX_QUOTE_LINES}줄을 넘는다: {start}-{end}")]
    return []


def check_evidence(point: str, evidence: list[dict], workspace: Path) -> list[dict]:
    """인용 목록을 본다. 좌표가 실재하고, 인용문이 그 줄 범위 안에 문자열로 있어야 한다."""
    violations: list[dict] = []
    for index, item in enumerate(evidence or []):
        where = f"evidence[{index}]"
        located = check_location(point, where, item, workspace)
        if located:
            violations.extend(located)
            continue
        target = _resolve(workspace, str(item["path"]))
        start, end = int(item["lines"][0]), int(item["lines"][1])
        window = "\n".join(_read_lines(target)[start - 1:end])
        quote = normalize(str(item.get("quote", ""))).strip()
        if not quote:
            violations.append(violation("quote_mismatch", point, where, "인용문이 비었다"))
        elif quote not in window:
            violations.append(violation(
                "quote_mismatch", point, where,
                f"인용문이 {item['path']}:{start}-{end} 안에 그대로 있지 않다"))
    return violations
