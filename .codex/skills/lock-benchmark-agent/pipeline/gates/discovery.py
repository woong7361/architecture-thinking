"""발견 세션 셋을 합친다.

세션은 서로의 출력을 보지 못한다. 결과는 같은 자리끼리 합치고, 그 자리를 몇 세션이 냈는지를 일치 수로 붙인다.
점수를 평균 내지 않는다. 평균을 내면 어느 세션이 왜 다르게 봤는지가 사라진다.

같은 자리를 세션마다 다른 표기로 적는다. 메서드를 `TypeName.methodName` 으로 적는 세션과 `methodName` 으로만
적는 세션이 섞이면, 정규화하지 않으면 한 자리가 두 항목으로 갈려 일치 수가 실제보다 작게 기록된다.
그래서 묶는 기준은 경로와 메서드의 마지막 조각이다.

후보를 고르지 않는다. 고르는 일은 압축 단계가 하고, 상한은 그 뒤에 `apply_cap` 이 적용한다.
잘린 후보도 돌려준다. 리포트에 남겨야 하기 때문이다.
"""

from __future__ import annotations

MAX_EVIDENCE = 3


def bare_method(method: str) -> str:
    """표기가 섞여도 같은 자리가 한 항목이 되도록 메서드 이름의 마지막 조각만 쓴다."""
    return str(method).rsplit(".", 1)[-1].strip()


def _key(candidate: dict) -> tuple[str, str]:
    return (str(candidate.get("path", "")).replace("\\", "/"), bare_method(candidate.get("method", "")))


def merge_sessions(sessions: list[dict]) -> dict:
    """세션들의 후보를 자리 단위로 합친다. 상한을 적용하지 않으므로 `cut` 이 없다."""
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
            # 한 세션이라도 락이 없는 자리로 봤으면 그렇게 둔다. 락이 없는 자리가 벤치마크로 얻을 것이 더 많다.
            if candidate.get("kind") == "read_modify_write":
                entry["kind"] = "read_modify_write"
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
    return {"sessions": len(sessions), "candidates": ordered}


def apply_cap(merged: dict, candidates: list[dict], cap: int) -> dict:
    """압축을 지난 후보에 상한을 적용한다.

    동률일 때 락이 없는 자리를 앞세운다. 이미 락이 걸린 자리는 그 락을 벗겨야 측정이 성립하므로 손이 더 가고,
    락이 없는 자리는 보호되지 않은 경쟁을 그대로 재므로 같은 비용으로 얻는 것이 많다.
    정렬이 파일 이름으로 떨어지면 어느 후보를 재는지가 알파벳 순서로 결정된다.
    """
    ordered = sorted(candidates,
                     key=lambda e: (-int(e.get("agreement", 0)),
                                    0 if e.get("kind") == "read_modify_write" else 1,
                                    e["path"], e["method"]))
    return {"sessions": merged["sessions"], "candidates": ordered[:cap], "cut": ordered[cap:]}
