"""발견 세션 셋을 합친다.

세션은 서로의 출력을 보지 못한다. 결과는 좌표 단위로 합집합을 만들고, 같은 좌표를 몇 세션이 냈는지를
일치 수로 붙인다. 점수를 평균 내지 않는다. 평균을 내면 어느 세션이 왜 다르게 봤는지가 사라진다.

후보를 고르지 않는다. 일치 수 내림차순으로 상한까지 전부 넣고, 잘린 후보도 돌려준다. 리포트에 남겨야 하기
때문이다.
"""

from __future__ import annotations

MAX_EVIDENCE = 3


def _key(candidate: dict) -> tuple[str, str]:
    return (str(candidate.get("path", "")).replace("\\", "/"), str(candidate.get("method", "")))


def merge_sessions(sessions: list[dict], cap: int) -> dict:
    merged: dict[tuple[str, str], dict] = {}
    for index, session in enumerate(sessions, start=1):
        for candidate in session.get("candidates", []):
            key = _key(candidate)
            entry = merged.get(key)
            if entry is None:
                entry = {
                    "path": key[0],
                    "method": key[1],
                    "lines": [int(candidate["lines"][0]), int(candidate["lines"][1])],
                    "kind": candidate.get("kind"),
                    "resource": candidate.get("resource", ""),
                    "evidence": [],
                    "why": [],
                    "sessions": [],
                }
                merged[key] = entry
            entry["lines"] = [min(entry["lines"][0], int(candidate["lines"][0])),
                              max(entry["lines"][1], int(candidate["lines"][1]))]
            if index not in entry["sessions"]:
                entry["sessions"].append(index)
            why = str(candidate.get("why", "")).strip()
            if why and why not in entry["why"]:
                entry["why"].append(why)
            for item in candidate.get("evidence", []):
                signature = (item.get("path"), tuple(item.get("lines", [])), item.get("quote"))
                known = {(e.get("path"), tuple(e.get("lines", [])), e.get("quote")) for e in entry["evidence"]}
                if signature not in known and len(entry["evidence"]) < MAX_EVIDENCE:
                    entry["evidence"].append(item)

    ordered = sorted(merged.values(), key=lambda e: (-len(e["sessions"]), e["path"], e["method"]))
    for number, entry in enumerate(ordered, start=1):
        entry["agreement"] = len(entry["sessions"])
        entry["id"] = f"cand-{number:02d}"
    return {
        "sessions": len(sessions),
        "candidates": ordered[:cap],
        "cut": ordered[cap:],
    }
