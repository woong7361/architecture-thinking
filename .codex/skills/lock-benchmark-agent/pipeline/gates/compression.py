"""압축 산출의 게이트.

받은 후보를 하나도 흘리지 않았는지, 묶음의 선언이 서로 맞는지를 코드가 가린다. 불변식이 업무 규칙인가는
가릴 수 없으므로 루브릭이 본다.

분모를 열거하고 빠진 것을 세는 방식을 2-1 하네스에서 가져왔다. 산출이 무엇을 다루지 않았는지는 산출만 보면
알 수 없고, 다뤄야 할 것의 목록과 맞대야 보인다.
"""

from __future__ import annotations

import re

from gates.coordinates import violation

# 열 이름을 가르는 구분자. 모델이 쉼표로도, 가운뎃점으로도, 줄바꿈으로도 적는다.
_SPLIT = re.compile(r"[,\u00b7\uff0c;\n]+")


def columns_of(text: str) -> list[str]:
    """열 목록 문장에서 열 이름만 뽑는다. 설명 문장이 붙어 있어도 첫 조각들만 센다.

    테이블로 수식한 이름과 수식하지 않은 이름을 같은 열로 본다. `alert_subscriptions.user_id` 와 `user_id` 는
    같은 열인데, 표기를 그대로 비교하면 같은 넷을 적어 놓고도 탈락한다. 실제로 그렇게 압축이 떨어졌다.
    """
    parts = [part.strip().strip(".") for part in _SPLIT.split(str(text or ""))]
    return [part.rsplit(".", 1)[-1] for part in parts if part and " " not in part]


def check_coverage(compression: dict, candidates: list[dict]) -> list[dict]:
    """받은 후보가 모두 묶음이나 폐기 목록에 한 번씩 들어 있는지 본다."""
    violations: list[dict] = []
    known = {c["id"] for c in candidates}
    seen: dict[str, list[str]] = {}

    for group in compression.get("groups", []):
        lead = group.get("lead")
        members = list(group.get("members", []))
        if lead not in members:
            violations.append(violation("lead_not_member", lead or "?", f"groups/{lead}",
                                        "lead 가 그 묶음의 members 에 없다"))
        for member in members:
            seen.setdefault(member, []).append(f"group:{lead}")
    for item in compression.get("pruned", []):
        seen.setdefault(item.get("candidate_id"), []).append("pruned")

    for cid in sorted(known - set(seen)):
        violations.append(violation("candidate_dropped", cid, "groups|pruned",
                                    "받은 후보가 묶음에도 폐기 목록에도 없다"))
    for cid, places in sorted(seen.items()):
        if cid not in known:
            violations.append(violation("candidate_unknown", str(cid), places[0],
                                        "받지 않은 후보 번호를 적었다"))
        elif len(places) > 1:
            violations.append(violation("candidate_twice", cid, ", ".join(places),
                                        "한 후보가 두 자리에 들어 있다"))
    return violations


def check_key_columns(compression: dict) -> list[dict]:
    """락 키가 불변식의 식별 열을 전부 포함하는지 본다.

    모자라면 키가 다른 요청이 같은 불변식 범위에 들어가 위반을 놓친다. 이것은 문자열 대조로 갈리므로 게이트다.
    키가 식별 열보다 넓은 경우는 전략에 따라 그럴 수밖에 없어 탈락으로 두지 않고 픽스처 단계의 축이 본다.
    """
    violations: list[dict] = []
    for group in compression.get("groups", []):
        lead = group.get("lead", "?")
        key = columns_of(group.get("lock_key"))
        identifying = columns_of(group.get("identifying_columns"))
        missing = [column for column in identifying if column not in key]
        if missing:
            violations.append(violation("key_misses_columns", lead, f"groups/{lead}/lock_key",
                                        f"식별 열 가운데 락 키에 없는 것: {', '.join(missing)}"))
    return violations


def check_exception_evidence(compression: dict) -> list[dict]:
    """예외를 적었으면 그 예외의 파일 위치도 적었는지 본다."""
    violations: list[dict] = []
    for group in compression.get("groups", []):
        lead = group.get("lead", "?")
        if str(group.get("exception", "")).strip() and not group.get("exception_evidence"):
            violations.append(violation("exception_unsourced", lead, f"groups/{lead}/exception",
                                        "예외를 적었는데 그것을 약속하는 파일 위치가 없다"))
    return violations


def check_all(compression: dict, candidates: list[dict]) -> dict:
    violations = check_coverage(compression, candidates)
    violations += check_key_columns(compression)
    violations += check_exception_evidence(compression)
    return {"violations": violations}
