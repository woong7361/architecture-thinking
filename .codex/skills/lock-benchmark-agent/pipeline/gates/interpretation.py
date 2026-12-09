"""해석 산출을 스코어카드에 대고 검증한다.

주장이 인용한 칸이 표에 있는가, 적은 수치가 그 칸의 값과 같은가, 실격된 전략을 권장하지 않았는가,
프로필이 없을 때 조건부 형식인가, 산포가 큰 통계를 표시 없이 인용하지 않았는가, 표본 부족으로 비운
백분위를 인용하지 않았는가, 어긋남 항목이 있는가. 전부 사실이므로 게이트가 본다.
맞는 수치로 틀린 결론을 냈는가는 루브릭의 `inference` 가 본다.
"""

from __future__ import annotations

JVM_LOCAL = {"SYNCHRONIZED", "REENTRANT_LOCK"}
PERCENTILES = {"p90", "p95", "p99"}

# 주장이 인용할 수 있는 지표 이름과 그것을 칸에서 꺼내는 경로.
METRICS = {
    "min": ("latency_ms", "min"),
    "p50": ("latency_ms", "p50"),
    "mean": ("latency_ms", "mean"),
    "p90": ("latency_ms", "p90"),
    "p95": ("latency_ms", "p95"),
    "p99": ("latency_ms", "p99"),
    "max": ("latency_ms", "max"),
    "tail_ratio": ("latency_ms", "tail_ratio"),
    "over_budget_rate": ("latency_ms", "over_budget_rate"),
    "wait_p50": ("wait_ms", "p50"),
    "wait_p95": ("wait_ms", "p95"),
    "wait_max": ("wait_ms", "max"),
    "wait_share": ("wait_ms", "share"),
    "achieved_rps": ("load", "achieved_rps"),
    "offered_rps": ("load", "offered_rps"),
    "send_lag_p95": ("load", "send_lag_ms", "p95"),
    "observed_conflict": ("conflict", "observed"),
    "attempts_p50": ("conflict", "attempts", "per_request_p50"),
    "attempts_p95": ("conflict", "attempts", "per_request_p95"),
    "failure_rate": ("failure", "rate"),
    "violations": ("invariant", "violations"),
}


def violation(rule: str, point: str, where: str, detail: str, verdict: str = "violation") -> dict:
    return {"rule": rule, "point": point, "where": where, "detail": detail, "verdict": verdict}


def cell_key(ref: dict) -> tuple[str, int, int]:
    return (str(ref["strategy"]), int(ref["arrival_rate"]), int(ref["group_size"]))


def index_cells(scorecard: dict) -> dict[tuple[str, int, float], dict]:
    return {cell_key(c["cell"]): c for c in scorecard.get("cells", [])}


def metric_value(cell: dict, metric: str):
    """지표 경로를 따라 값을 읽는다. 경로가 두 단계인 지표와 세 단계인 지표가 섞여 있다."""
    node = cell
    for step in METRICS[metric]:
        if not isinstance(node, dict):
            return None
        node = node.get(step)
    return node


def _close(expected, actual) -> bool:
    if expected is None or actual is None:
        return False
    try:
        e, a = float(expected), float(actual)
    except (TypeError, ValueError):
        return False
    return abs(e - a) <= max(0.0005, abs(e) * 0.005)


# 칸을 비울 수 있는 이유. 라이브러리의 EmptyReason 과 같아야 하고 리허설이 그것을 검사한다.
EMPTY_REASONS = ("ABSENT_IN_TARGET", "NO_ADAPTER", "TIME_LIMIT")


def check_empty_cells(scorecard: dict, expected: list[str]) -> list[dict]:
    """빈 칸의 이유가 받아들일 만한지 본다.

    이유가 닫힌 목록 밖이면 위반이다. 그리고 하네스가 스스로 구한 사실과 어긋나면 위반이다. 추출기가 대상에서
    그 방식의 지점을 찾았는데 칸이 "대상에 없다"로 비면, 비운 쪽의 주장이 사실과 모순이다.

    이 검사가 필요한 이유는 비우는 것이 가장 싼 경로이기 때문이다. 커버리지만 세면 이유가 무엇이든 통과하므로
    탈출구가 조건 없이 열린다.
    """
    out: list[dict] = []
    for item in scorecard.get("empty", []):
        strategy = str(item.get("strategy"))
        where = f"{strategy}/{item.get('arrival_rate')}ps/g{item.get('group_size')}"
        code = item.get("code")
        if code not in EMPTY_REASONS:
            out.append(violation("empty_reason_unknown", "grid", where,
                                 f"닫힌 목록 밖의 이유로 칸을 비웠다: {code!r}"))
        elif code == "ABSENT_IN_TARGET" and strategy in expected:
            out.append(violation("empty_contradicts_evidence", "grid", where,
                                 f"추출기가 대상에서 {strategy} 의 지점을 찾았는데 대상에 없다고 비웠다"))
    coverage = scorecard.get("coverage") or {}
    if not coverage.get("covered"):
        out.append(violation("coverage_gap", "grid", "coverage",
                             f"기대 {coverage.get('expected')}칸인데 측정 {coverage.get('measured')}칸, "
                             f"비움 {coverage.get('empty')}칸이다"))
    return out


def disqualified(scorecard: dict) -> set[str]:
    """불변식 위반이 하나라도 있는 전략. 어느 칸에서든 위반이면 그 전략은 상호배제에 실패한 것이다."""
    out: set[str] = set()
    for cell in scorecard.get("cells", []):
        if cell.get("invariant", {}).get("violations", 0) > 0:
            out.add(str(cell["cell"]["strategy"]))
    return out


def check_claims(analysis: dict, scorecard: dict) -> list[dict]:
    cells = index_cells(scorecard)
    violations: list[dict] = []
    for claim in analysis.get("claims", []):
        cid = claim.get("id", "?")
        caveats = {str(c).lower() for c in claim.get("caveats", [])}
        for index, ref in enumerate(claim.get("cells", [])):
            where = f"cells[{index}]"
            try:
                key = cell_key(ref)
            except (KeyError, TypeError, ValueError):
                violations.append(violation("cell_absent", cid, where,
                                            "조건 좌표가 strategy·arrival_rate·group_size 셋이 아니다"))
                continue
            cell = cells.get(key)
            if cell is None:
                violations.append(violation("cell_absent", cid, where, f"스코어카드에 없는 칸이다: {key}"))
                continue
            metric = ref.get("metric")
            if metric not in METRICS:
                violations.append(violation("metric_unknown", cid, where, f"모르는 지표다: {metric}"))
                continue
            latency = cell.get("latency_ms", {})
            if metric in PERCENTILES and metric in latency.get("insufficient", []):
                violations.append(violation("sample_insufficient", cid, where,
                                            f"{metric} 는 표본 부족으로 비운 통계다"))
                continue
            actual = metric_value(cell, metric)
            if actual is None:
                violations.append(violation("metric_absent", cid, where, f"그 칸에 {metric} 값이 없다"))
                continue
            if not _close(ref.get("value"), actual):
                violations.append(violation("value_mismatch", cid, where,
                                            f"{metric} 는 {actual} 인데 {ref.get('value')} 로 적었다"))
            if metric in latency.get("spread_exceeded", []) and "spread" not in caveats:
                violations.append(violation("spread_unflagged", cid, where,
                                            f"{metric} 는 반복 사이 산포가 큰 통계인데 caveats 에 spread 표시가 없다"))
    return violations


def check_recommendation(analysis: dict, scorecard: dict, profile: dict | None) -> list[dict]:
    rec = analysis.get("recommendation") or {}
    out: list[dict] = []
    banned = disqualified(scorecard)
    instances = int((profile or {}).get("instances", 1) or 1)
    kind = rec.get("kind")
    if profile is None and kind != "conditional":
        out.append(violation("conditional_required", "recommendation", "kind",
                             "프로필이 없으면 권장은 구역별 조건부여야 한다"))
    if profile is not None and kind != "single":
        out.append(violation("single_required", "recommendation", "kind",
                             "프로필이 있으면 그 지점의 칸을 읽어 전략 하나를 골라야 한다. 조건은 conditions 에 적는다"))
    strategies = []
    if kind == "single":
        strategies.append(("strategy", rec.get("strategy")))
    for index, region in enumerate(rec.get("regions", []) or []):
        strategies.append((f"regions[{index}]", region.get("strategy")))
    for where, strategy in strategies:
        if strategy is None:
            out.append(violation("strategy_absent", "recommendation", where, "전략이 비어 있다"))
            continue
        if strategy == "NONE" or strategy in banned:
            out.append(violation("disqualified_recommended", "recommendation", where,
                                 f"{strategy} 는 불변식 위반으로 실격된 전략이다"))
        if instances >= 2 and strategy in JVM_LOCAL:
            out.append(violation("jvm_local_recommended", "recommendation", where,
                                 f"인스턴스가 {instances} 인데 한 JVM 안에서만 효력이 있는 {strategy} 를 권장했다"))
    return out


def check_divergence(analysis: dict, scorecard: dict) -> list[dict]:
    div = analysis.get("divergence") or {}
    cells = index_cells(scorecard)
    if not div.get("cells"):
        return [violation("divergence_absent", "divergence", "cells", "일반론과 어긋난 칸 항목이 비어 있다")]
    out: list[dict] = []
    for index, ref in enumerate(div["cells"]):
        try:
            if cell_key(ref) not in cells:
                out.append(violation("cell_absent", "divergence", f"cells[{index}]", f"없는 칸: {cell_key(ref)}"))
        except (KeyError, TypeError, ValueError):
            out.append(violation("cell_absent", "divergence", f"cells[{index}]", "칸 좌표가 셋이 아니다"))
    return out


def check_behind(analysis: dict, scorecard: dict) -> list[dict]:
    """들어오는 속도를 따라가지 못한 전략을 권장했는지 본다.

    밀린 요청이 집계에 들어오지 않아 그 전략의 지연 분포가 실제보다 좋게 보인다. 표의 참거짓 하나를
    읽으면 갈리므로 판단이 아니라 게이트다.
    """
    behind = {(c["cell"]["strategy"]) for c in scorecard.get("cells", [])
              if not (c.get("load") or {}).get("kept_up", True)}
    if not behind:
        return []
    picked: list[str] = []
    recommendation = analysis.get("recommendation") or {}
    for region in recommendation.get("regions") or []:
        if region.get("strategy"):
            picked.append(region["strategy"])
    if recommendation.get("strategy"):
        picked.append(recommendation["strategy"])
    bad = sorted({s for s in picked if s in behind})
    return [violation("behind_recommended", "recommendation", "recommendation",
                      f"들어오는 속도를 따라가지 못한 전략을 권장했다: {', '.join(bad)}")] if bad else []


def check_all(analysis: dict, scorecard: dict, profile: dict | None) -> dict:
    violations = check_claims(analysis, scorecard)
    violations += check_recommendation(analysis, scorecard, profile)
    violations += check_divergence(analysis, scorecard)
    violations += check_behind(analysis, scorecard)
    return {"violations": violations}


def compact_scorecard(scorecard: dict) -> dict:
    """모델에 넘기는 스코어카드. 히스토그램은 리포트가 그리므로 빼고, 조건의 통계만 남긴다.

    블록 이름을 여기에 적어 두므로, 스코어카드에 블록이 생기거나 이름이 바뀌면 이 목록도 함께 고쳐야 한다.
    고치지 않으면 그 블록이 해석에 전달되지 않고, 해석은 그 값이 비었다고 적는다. 실제로 처리한 속도가
    그렇게 빠져서 "어느 전략이 들어오는 속도를 따라갔는지 확인할 수 없다"는 한계로 기록됐다.
    """
    cells = []
    for cell in scorecard.get("cells", []):
        latency = dict(cell.get("latency_ms", {}))
        latency.pop("histogram", None)
        cells.append({
            "cell": cell["cell"],
            "samples": cell.get("samples"),
            "invariant": cell.get("invariant"),
            "latency_ms": latency,
            "wait_ms": cell.get("wait_ms"),
            "load": cell.get("load"),
            "conflict": cell.get("conflict"),
            "failure": cell.get("failure"),
        })
    return {
        "environment": scorecard.get("environment"),
        "config": scorecard.get("config"),
        "coverage": scorecard.get("coverage"),
        "disqualified": sorted(disqualified(scorecard)),
        "metrics": sorted(METRICS),
        "cells": cells,
        "empty": scorecard.get("empty", []),
    }
