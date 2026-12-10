"""run 폴더를 읽어 report.md 를 만든다.

리포트는 하네스가 다시 쓴다. 사람이 쓴 판정을 여기 두면 다음 run 에 덮인다. 사람의 판정은 마지막 절인
판정 시트를 읽고 다른 곳에 적는다.

사용법:
    python pipeline/report.py --run-id <run 폴더 이름>
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent
SKILL_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

import chart  # noqa: E402
from gates.interpretation import disqualified  # noqa: E402

RUNS_DIR = SKILL_ROOT / "runs"

WARNING = ("이 리포트가 나왔다는 것은 주장이 참이라는 뜻이 아니라, 사람이 대조할 자료가 갖춰졌다는 뜻이다. "
           "측정으로 닫힌 항목과 추정으로 남은 항목은 마지막 절에 나눠 적었다.")

# 게이트 규칙 전체. 어느 run 에서도 탈락시킨 적이 없는 규칙은 공허 후보로 run 요약에 올린다.
KNOWN_RULES = [
    "coordinate_absent", "quote_mismatch", "file_missing", "compile", "sequential", "breaks_at_full_conflict",
    "holds_at_zero_conflict", "variant", "role_breach", "schema_violation", "cell_absent", "value_mismatch",
    "sample_insufficient", "spread_unflagged", "disqualified_recommended", "jvm_local_recommended",
    "conditional_required", "divergence_absent", "metric_unknown", "metric_absent",
    "empty_reason_unknown", "empty_contradicts_evidence", "coverage_gap",
    "variant_source_absent", "variant_impl_missing", "same_work_absent", "variant_impl_unclaimed",
    "candidate_dropped", "candidate_twice", "candidate_unknown", "lead_not_member",
    "key_misses_columns", "exception_unsourced",
    "invariant_drift", "target_moved", "target_in_out_of_scope",
    "extra_work_absent", "extra_work_metric_absent",
    "write_scope",
]

BARS = " ▁▂▃▄▅▆▇█"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def fmt(value, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "예" if value else "아니오"
    if isinstance(value, (int,)):
        return str(value)
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if v != v:
        return "—"
    return f"{v:.{digits}f}"


def pct(value) -> str:
    return "—" if value is None else f"{float(value) * 100:.1f}%"


def refilled(lat: dict, name: str) -> tuple[str, bool]:
    """백분위 칸의 표시 문자열과 되읽은 값인지 여부.

    표본이 모자라 비운 백분위는 합친 히스토그램에서 되읽어 채운다. 비워 두면 분포의 위쪽을 전혀 볼
    수 없고, 되읽은 값이라도 어느 구간에 있는지는 알려 준다. 측정한 값과 섞이지 않게 근사 기호를 붙인다.
    """
    value = lat.get(name)
    if value is not None:
        return fmt(value), False
    p = int(name[1:]) / 100.0
    derived = chart.quantile(chart.cdf(lat.get("histogram") or {"edges_ms": [], "counts": []}), p)
    if derived is None:
        return "—", False
    return f"≈{derived:.1f}", True


def sparkline(counts: list[int]) -> str:
    top = max(counts) if counts else 0
    if top == 0:
        return " " * len(counts)
    return "".join(BARS[min(8, round(c / top * 8))] if c else " " for c in counts)


def rank(cells: list[dict], scorecard: dict) -> list[tuple[str, str]]:
    """한 조건 안의 전략 순위. 실격 → 예산 초과율 → p99(없으면 p95) → p50. 산포 안이면 동률로 적는다."""
    banned = disqualified(scorecard)

    def key(cell):
        lat = cell["latency_ms"]
        tail = lat.get("p99") if lat.get("p99") is not None else lat.get("p95")
        return (lat.get("over_budget_rate") or 0.0, tail if tail is not None else float("inf"), lat.get("p50") or 0.0)

    eligible = [c for c in cells if c["cell"]["strategy"] not in banned]
    ordered = sorted(eligible, key=key)
    out = []
    for index, cell in enumerate(ordered):
        note = ""
        if index > 0:
            prev = ordered[index - 1]
            spread = max(prev["latency_ms"].get("spread_pct", {}).get("p50", 0) or 0,
                         cell["latency_ms"].get("spread_pct", {}).get("p50", 0) or 0)
            a, b = prev["latency_ms"].get("p50") or 0, cell["latency_ms"].get("p50") or 0
            if a and abs(a - b) / a * 100 <= spread:
                note = "앞과 동률. p50 차이가 산포 안"
        out.append((cell["cell"]["strategy"], note))
    for cell in cells:
        if cell["cell"]["strategy"] in banned:
            out.append((cell["cell"]["strategy"], "실격. 불변식 위반"))
    return out


def cellref(ref: dict) -> str:
    return (f"{ref['strategy']} 초당 {ref['arrival_rate']}건 한 자리에 {ref['group_size']}건 "
            f"{ref['metric']}={fmt(ref.get('value'), 4)}")


# ---------------------------------------------------------------- 절

def section_summary(run_dir: Path, ledger: list[dict], candidates: dict | None, fixtures: list[dict],
                    scorecards: dict[str, dict], selected: dict | None = None) -> list[str]:
    lines = ["## run 요약", ""]
    run = next((r for r in ledger if r["kind"] == "run"), {})
    lines.append(f"- 대상: `{run.get('source', '?')}`")
    lines.append(f"- 사본: `{run.get('workspace', '?')}`")
    expected = run.get("expected_strategies")
    if expected is not None:
        lines.append(f"- 추출기가 대상에서 찾은 전략: {', '.join(expected) or '없음'}. "
                     f"이 전략들은 픽스처가 변형을 제공해야 게이트를 지난다.")
    if candidates:
        lines.append(f"- 발견 세션 {candidates['sessions']}개가 서로 다른 자리 "
                     f"{len(candidates['candidates'])}개를 냈다.")
    if selected:
        lines.append(f"- 압축: 자리 {selected['received']}개 가운데 묶음 {selected['groups']}개, "
                     f"폐기 {len(selected['pruned'])}개, 채점 탈락 {len(selected['dropped'])}개. "
                     f"측정까지 간 후보 {len(selected['selected'])}개, 상한에 밀린 후보 "
                     f"{len(selected['cut'])}개.")
    status = Counter(f["status"] for f in fixtures)
    lines.append("- 픽스처 상태: " + (", ".join(f"{k} {v}" for k, v in sorted(status.items())) or "없음"))
    empty = sum(len(s.get("empty", [])) for s in scorecards.values())
    lines.append(f"- 스코어카드 {len(scorecards)}개, 빈 칸 {empty}개")
    terminals = []
    for r in ledger:
        if r["kind"] == "terminal":
            entry = f"{r.get('candidate', '?')} {r.get('status')} ({r.get('reason')})"
            if entry not in terminals:
                terminals.append(entry)
    if terminals:
        lines.append("- 상한에 걸린 자리: " + ", ".join(terminals))
    aborts = [r for r in ledger if r["kind"] == "abort"]
    for r in aborts:
        lines.append(f"- 중단: {r.get('error')} — {str(r.get('detail', ''))[:200]}")
    fired = {v["rule"] for r in ledger if r["kind"] in ("gate", "schema") for v in r.get("violations", [])}
    hollow = [rule for rule in KNOWN_RULES if rule not in fired]
    lines.append(f"- 이 run 에서 탈락시킨 규칙: {sorted(fired) or '없음'}")
    lines.append(f"- 탈락시킨 적 없는 규칙 (공허 후보): {len(hollow)}개. 여러 run 을 모아 다시 본다.")
    env = next((s.get("environment") for s in scorecards.values() if s.get("environment")), None)
    if env:
        lines.append("- 환경: " + ", ".join(f"{k}={v}" for k, v in env.items()))
    lines.append("")
    return lines


def section_compression(selected: dict | None) -> list[str]:
    """압축이 무엇을 버렸는지 적는다. 측정하지 않은 자리는 리포트에만 남는다."""
    if not selected:
        return []
    lines = ["## 압축", "", "발견한 자리를 그 자리가 지키는 불변식으로 묶었다. 데이터 불변식이 없는 자리는 "
             "이 측정으로 다룰 수 없어 버렸다.", ""]
    if selected["pruned"]:
        lines += ["### 폐기한 자리", "", "| 후보 | 근거 위치 | 이유 |", "| --- | --- | --- |"]
        for item in selected["pruned"]:
            where = item.get("where", {})
            spot = f"`{where.get('path', '?')}:{where.get('lines', ['?'])[0]}`"
            lines.append(f"| {item['candidate_id']} | {spot} | {item['reason']} |")
        lines.append("")
    if selected["dropped"]:
        lines += ["### 채점에서 떨어진 묶음", "",
                  "불변식이 업무 규칙이 아니라고 판정된 묶음이다. 고치지 않고 버린다.", "",
                  "| 묶음 | 이유 |", "| --- | --- |"]
        for item in selected["dropped"]:
            lines.append(f"| {item['lead']} | {item['detail']} |")
        lines.append("")
    if selected["cut"]:
        lines.append(f"- 상한에 밀려 측정하지 않은 묶음: {', '.join(selected['cut'])}")
        lines.append("")
    return lines


def section_discovery(candidate: dict) -> list[str]:
    lines = ["#### 발견", ""]
    lines.append(f"- 위치: `{candidate['path']}` `{candidate['method']}` {candidate['lines'][0]}-{candidate['lines'][1]}행")
    lines.append(f"- 종류: {candidate['kind']}, 일치 {candidate['agreement']}, 세션 {candidate['sessions']}")
    lines.append(f"- 자원: {candidate['resource']}")
    for why in candidate.get("why", []):
        lines.append(f"- 왜 깨지는가: {why}")
    if candidate.get("invariant"):
        lines.append(f"- 확정된 불변식: {candidate['invariant']}")
        lines.append(f"- 식별 열: {candidate.get('identifying_columns', '?')} / 락 키: {candidate.get('lock_key', '?')}")
        if candidate.get("members") and len(candidate["members"]) > 1:
            lines.append(f"- 같은 불변식을 지키는 자리: {', '.join(candidate['members'])}")
        if candidate.get("exception"):
            lines.append(f"- 규칙이 허용하는 예외: {candidate['exception']}")
    for ev in candidate.get("evidence", [])[:1]:
        lines.append(f"- 근거 `{ev['path']}:{ev['lines'][0]}-{ev['lines'][1]}`")
        lines.append("")
        lines.append("```")
        lines.extend(ev["quote"].splitlines())
        lines.append("```")
    lines.append("")
    return lines


def section_fixture(fixture: dict | None, ledger: list[dict], cid: str) -> list[str]:
    lines = ["#### 픽스처", ""]
    if not fixture:
        lines.append("픽스처 단계가 돌지 않았다.")
        lines.append("")
        return lines
    lines.append(f"- 상태: **{fixture['status']}** (iteration {fixture.get('iteration')})")
    spec = fixture.get("spec") or {}
    if spec:
        lines.append(f"- 불변식 (추정. 사람이 대조할 것): {spec.get('invariant')}")
        lines.append(f"- 확인 방법: {spec.get('invariant_check')}")
        lines.append(f"- 락 키: {spec.get('lock_key')}. keyIndex 가 바꾸는 열: {spec.get('key_index_changes')}")
        lines.append("- 근거: " + ", ".join(f"`{e['path']}:{e['lines'][0]}-{e['lines'][1]}`" for e in spec.get("evidence", [])))
        for item in spec.get("out_of_scope", []):
            lines.append(f"- 범위 밖 `{item['path']}:{item['lines'][0]}-{item['lines'][1]}`: {item['reason']}")
        sources = spec.get("variant_sources") or {}
        if sources:
            lines.append("")
            lines.append("| 전략 | 코드가 어디서 왔나 | 부르는 것 | 같은 업무라고 보는 근거 |")
            lines.append("| --- | --- | --- | --- |")
            for strategy, entry in sorted(sources.items()):
                origin = "대상에 있던 코드" if entry["origin"] == "target" else "**하네스가 더한 구현**"
                lines.append(f"| {strategy} | {origin} | `{entry['calls']}` | {entry.get('same_work', '—')} |")
            if any(e["origin"] == "harness" for e in sources.values()):
                lines.append("")
                lines.append("하네스가 더한 구현의 숫자는 대상의 코드에서 나온 것이 아니다. 얹힌 내용은 "
                             f"`{cid}.laid.i{fixture.get('iteration')}.diff` 에 있고 사람이 대조할 자리다.")
    gates = fixture.get("gates") or []
    if gates:
        lines.append("")
        lines.append("| 게이트 | 결과 | 상세 |")
        lines.append("| --- | --- | --- |")
        for g in gates:
            lines.append(f"| {g['gate']} | {g['status']} | {g['detail']} |")
    history = [r for r in ledger if r["kind"] == "gate" and r.get("candidate") == cid and r.get("stage", "").startswith("fixture_")]
    if history:
        lines.append("")
        lines.append("정제 이력:")
        for r in history:
            rules = Counter(v["rule"] for v in r.get("violations", []))
            lines.append(f"- iteration {r.get('iteration')} {r.get('stage')} {r.get('status', '')}: "
                         + (", ".join(f"{k}×{v}" for k, v in rules.items()) or "위반 없음"))
    evaluation = fixture.get("eval")
    if evaluation:
        lines.append("")
        lines.append("| 축 | 칸 | 근거 |")
        lines.append("| --- | --- | --- |")
        for item in evaluation.get("items", []):
            for axis, box in item.get("axes", {}).items():
                lines.append(f"| {axis} | {box['box']} | {box['basis']} |")
    for v in fixture.get("violations", []) or []:
        lines.append(f"- 남은 위반 `{v['rule']}` {v.get('where', '')}: {v['detail'][:300]}")
    lines.append("")
    return lines


def section_scorecard(scorecard: dict | None, grid_violations: list[dict] | None = None) -> list[str]:
    lines = ["#### 스코어카드", ""]
    if not scorecard:
        lines.append("격자가 돌지 않았다.")
        lines.append("")
        return lines
    if grid_violations:
        lines.append("**이 표로 결론을 내지 않았다.** 빈 칸의 이유가 하네스가 구한 사실과 어긋난다.")
        lines.append("")
        for v in grid_violations:
            lines.append(f"- `{v['rule']}` {v.get('where', '')}: {v['detail']}")
        lines.append("")
    cov = scorecard.get("coverage", {})
    lines.append(f"- 커버리지: 기대 {cov.get('expected')}칸, 측정 {cov.get('measured')}칸, 빈 칸 {cov.get('empty')}개, "
                 f"{'통과' if cov.get('covered') else '미달'}")
    banned = disqualified(scorecard)
    if banned:
        lines.append(f"- 실격 (불변식 위반): {', '.join(sorted(banned))}")
    for e in scorecard.get("empty", []):
        lines.append(f"- 빈 조건 {e['strategy']} 초당 {e['arrival_rate']}건 한 자리에 {e['group_size']}건: "
                     f"`{e.get('code')}` {e.get('detail', '')}")
    lines.append("")
    conditions = sorted({(c["cell"]["arrival_rate"], c["cell"]["group_size"]) for c in scorecard.get("cells", [])})
    for rate, group in conditions:
        cells = [c for c in scorecard["cells"]
                 if c["cell"]["arrival_rate"] == rate and c["cell"]["group_size"] == group]
        places = next((c["samples"].get("places") for c in cells), None)
        lines.append(f"##### 초당 {rate}건이 들어오고 한 자리에 {group}건씩 몰린다")
        lines.append("")
        crowd = ("요청마다 다른 자리를 노려 서로 기다릴 일이 없다" if group == 1
                 else f"{group}건이 같은 자리를 노린 뒤 다음 자리로 넘어간다. 그 {group}건은 "
                      f"{group / rate * 1000:.0f}ms 안에 들어온다")
        lines.append(f"{crowd}. 쓰이는 자리는 {places}개다. 충돌이 실제로 일어났는지는 관측 충돌 칸에 있다.")
        lines.append("")
        behind = [c["cell"]["strategy"] for c in cells if not (c.get("load") or {}).get("kept_up", True)]
        if behind:
            lines.append(f"**이 속도를 따라가지 못한 전략**: {', '.join(sorted(behind))}. "
                         f"지연 분포만 보면 느린 전략과 구별되지 않으므로 처리한 속도를 함께 읽는다.")
            lines.append("")
        lines.append("| 전략 | 최소 | p50 | p95 | p99 | 최대 | 예산 초과 | 처리한 속도 | 따라감 | 대기 비중 | 관측 충돌 | 재시도 p95 | 실패 | 위반 | 표시 |")
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |")
        for c in sorted(cells, key=lambda x: x["cell"]["strategy"]):
            lat = c["latency_ms"]
            wait = c.get("wait_ms") or {}
            flags = []
            p95_text, p95_refilled = refilled(lat, "p95")
            p99_text, p99_refilled = refilled(lat, "p99")
            if lat.get("insufficient"):
                marks = [n for n in lat["insufficient"]
                         if (n == "p95" and p95_refilled) or (n == "p99" and p99_refilled)]
                flags.append(f"{'/'.join(marks)} 는 표본이 모자라 되읽은 값" if marks == lat["insufficient"]
                             else "표본 부족 " + "/".join(lat["insufficient"])
                             + (f", {'/'.join(marks)} 는 되읽은 값" if marks else ""))
            if lat.get("pooled"):
                flags.append("/".join(lat["pooled"]) + " 는 실행을 합친 표본에서 계산")
            if lat.get("spread_exceeded"):
                flags.append("산포 큼 " + "/".join(lat["spread_exceeded"]))
            load = c.get("load") or {}
            attempts = (c.get("conflict") or {}).get("attempts") or {}
            lines.append(
                f"| {c['cell']['strategy']} | {fmt(lat.get('min'))} | {fmt(lat.get('p50'))} | {p95_text} | "
                f"{p99_text} | {fmt(lat.get('max'))} | {pct(lat.get('over_budget_rate'))} | "
                f"{fmt(load.get('achieved_rps'), 0)} | {'예' if load.get('kept_up') else '**아니오**'} | "
                f"{pct(wait.get('share')) if wait else '—'} | {pct(c['conflict'].get('observed'))} | "
                f"{fmt(attempts.get('per_request_p95'), 1)} | {pct(c['failure'].get('rate'))} | "
                f"{c['invariant'].get('violations')} | {', '.join(flags)} |")
        lines.append("")
        edges = None
        for c in cells:
            edges = c["latency_ms"]["histogram"]["edges_ms"]
            break
        lines.append(f"![{chart.condition_title(rate, group)}](chart-{rate}-{group}.svg)")
        lines.append("")
        lines.append("가로축은 지연이고 세로축은 그 지연 아래로 들어온 요청의 비율이다. "
                     "선이 왼쪽에서 빨리 올라갈수록 빠르고, 오른쪽으로 길게 누울수록 느린 요청이 길게 남는다.")
        lines.append("")
        if any(c["latency_ms"].get("insufficient") for c in cells):
            lines.append("근사 기호가 붙은 백분위는 이 그림의 분포에서 되읽은 값이다. 표의 다른 백분위는 실행마다 "
                         "따로 구한 뒤 실행 사이 중앙값을 적은 값이므로, 되읽은 값이 최대 칸보다 클 수 있다.")
            lines.append("")
        if edges:
            lines.append("지연 분포. 구간 경계 ms: " + ", ".join(str(int(e)) for e in edges) + ", 이상")
            lines.append("")
            lines.append("```")
            for c in sorted(cells, key=lambda x: x["cell"]["strategy"]):
                counts = c["latency_ms"]["histogram"]["counts"]
                lines.append(f"{c['cell']['strategy']:15s} {sparkline(counts)}  n={sum(counts)}")
            lines.append("```")
            lines.append("")
        ranked = rank(cells, scorecard)
        lines.append("순위 (실격 → 예산 초과율 → p99 또는 p95 → p50): " + " → ".join(
            f"{s}" + (f" ({note})" if note else "") for s, note in ranked))
        lines.append("")
    return lines


def section_interpretation(interp: dict | None) -> list[str]:
    lines = ["#### 해석", ""]
    if not interp:
        lines.append("해석 단계가 돌지 않았다.")
        lines.append("")
        return lines
    lines.append(f"- 상태: **{interp['status']}** (iteration {interp.get('iteration')})")
    analysis = interp.get("analysis") or {}
    for claim in analysis.get("claims", []):
        lines.append(f"- {claim['id']}: {claim['sentence']}")
        for ref in claim.get("cells", []):
            lines.append(f"  - {cellref(ref)}")
        if claim.get("caveats"):
            lines.append(f"  - 표시: {', '.join(claim['caveats'])}")
    rec = analysis.get("recommendation") or {}
    if rec:
        lines.append("")
        if rec.get("kind") == "single":
            lines.append(f"**권장: {rec.get('strategy')}**")
        else:
            lines.append("**권장 (조건부)**")
            for region in rec.get("regions", []):
                lines.append(f"- {region['when']}: {region['strategy']}")
        lines.append(f"- 한정 조건: {', '.join(rec.get('conditions', [])) or '없음'}")
        lines.append(f"- 근거 주장: {', '.join(rec.get('based_on', []))}")
        if rec.get("gives_up"):
            lines.append(f"- 치르는 것: {rec['gives_up']}")
    div = analysis.get("divergence") or {}
    if div:
        lines.append("")
        lines.append(f"**일반론과 어긋난 칸.** 일반론: {div.get('general_claim')}")
        for ref in div.get("cells", []):
            lines.append(f"- {cellref(ref)}")
        lines.append(f"- 이 조건에서 왜 그런가: {div.get('mechanism')}")
        if div.get("holds_when"):
            lines.append(f"- 일반론이 참이 되는 조건: {div['holds_when']}")
    if analysis.get("limits"):
        lines.append("")
        lines.append("한계:")
        for limit in analysis["limits"]:
            lines.append(f"- {limit}")
    evaluation = interp.get("eval")
    if evaluation:
        lines.append("")
        lines.append("| 축 | 대상 | 칸 | 근거 |")
        lines.append("| --- | --- | --- | --- |")
        for item in evaluation.get("inference", []):
            lines.append(f"| inference | {item['claim_id']} | {item['box']} | {item['basis']} |")
        for axis in ("scope", "divergence"):
            box = evaluation.get(axis)
            if box:
                lines.append(f"| {axis} | — | {box['box']} | {box['basis']} |")
    if interp.get("counter"):
        lines.append("")
        lines.append("반론이 지목한 반대 칸:")
        for item in interp["counter"]:
            lines.append(f"- {item['claim_id']}: " + "; ".join(
                f"{c['strategy']} 초당 {c['arrival_rate']}건 한 자리에 {c['group_size']}건 "
                f"{c.get('metric') or ''}" for c in item["cells"]))
    for v in interp.get("violations", []) or []:
        lines.append(f"- 남은 위반 `{v['rule']}` {v.get('where', '')}: {v['detail'][:300]}")
    lines.append("")
    return lines


def section_verdict_sheet(entries: list[dict]) -> list[str]:
    lines = ["## 판정 시트", "",
             "측정으로 닫힌 항목은 숫자가 곧 판정이다. 추정으로 남은 항목은 사람이 좌표를 열어 대조한다. "
             "기각이 한 건도 없으면 이 기록은 \"AI가 맞다고 한다\"를 한 겹 포장한 것이다.", ""]
    lines.append("| 후보 | 항목 | 성격 | 내용 | 대조할 좌표 | 판정 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for e in entries:
        lines.append(f"| {e['cid']} | {e['item']} | {e['kind']} | {e['content']} | {e['where']} |  |")
    lines.append("")
    return lines


def render(run_dir: Path) -> str:
    ledger_path = run_dir / "ledger.jsonl"
    ledger = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines() if line] if ledger_path.exists() else []
    candidates = read_json(run_dir / "candidates.json")
    selected = read_json(run_dir / "selected.json")
    fixtures: list[dict] = []
    scorecards: dict[str, dict] = {}
    interpretations: dict[str, dict] = {}
    ordered = (selected or candidates or {}).get("candidates", [])
    for cand in ordered:
        cid = cand["id"]
        fixture = read_json(run_dir / f"{cid}.fixture.json")
        if fixture:
            fixtures.append(fixture)
        scorecard = read_json(run_dir / f"{cid}.scorecard.json")
        if scorecard:
            scorecards[cid] = scorecard
        interp = read_json(run_dir / f"{cid}.interpretation.json")
        if interp:
            interpretations[cid] = interp

    lines = [f"# 락 벤치마크 리포트 — run `{run_dir.name}`", "", f"> {WARNING}", ""]
    lines += section_summary(run_dir, ledger, candidates, fixtures, scorecards, selected)
    lines += section_compression(selected)

    verdict_entries: list[dict] = []
    lines.append("## 후보")
    lines.append("")
    if not ordered:
        lines.append("후보가 없다. 발견 단계가 돌지 않았거나 좌표 게이트를 지난 후보가 없다.")
        lines.append("")
    for cand in ordered:
        cid = cand["id"]
        lines.append(f"### {cid} — `{cand['path']}` `{cand['method']}`")
        lines.append("")
        lines += section_discovery(cand)
        fixture = next((f for f in fixtures if f["candidate_id"] == cid), None)
        lines += section_fixture(fixture, ledger, cid)
        grid_violations = (read_json(run_dir / f"{cid}.grid-violations.json") or {}).get("violations")
        lines += section_scorecard(scorecards.get(cid), grid_violations)
        lines += section_interpretation(interpretations.get(cid))

        verdict_entries.append({"cid": cid, "item": "후보 좌표", "kind": "측정",
                                "content": f"일치 {cand['agreement']}/{(candidates or {}).get('sessions', '?')}",
                                "where": f"`{cand['path']}:{cand['lines'][0]}-{cand['lines'][1]}`"})
        if fixture and fixture.get("spec"):
            spec = fixture["spec"]
            verdict_entries.append({"cid": cid, "item": "불변식이 업무 규칙인가", "kind": "추정",
                                    "content": spec.get("invariant", ""),
                                    "where": ", ".join(f"`{e['path']}:{e['lines'][0]}-{e['lines'][1]}`" for e in spec.get("evidence", []))})
            verdict_entries.append({"cid": cid, "item": "양쪽 빨간불", "kind": "측정",
                                    "content": ", ".join(f"{g['gate']}={g['status']}" for g in fixture.get("gates", [])) or fixture["status"],
                                    "where": f"`{cid}.gates.i{fixture.get('iteration')}.json`"})
            for strategy, entry in sorted((spec.get("variant_sources") or {}).items()):
                if entry["origin"] == "harness":
                    verdict_entries.append({
                        "cid": cid, "item": f"{strategy} 변형이 invoke 와 같은 업무인가", "kind": "추정",
                        "content": entry.get("same_work", ""),
                        "where": f"`{cid}.laid.i{fixture.get('iteration')}.diff`"})
        if cid in scorecards:
            banned = disqualified(scorecards[cid])
            verdict_entries.append({"cid": cid, "item": "실격 전략", "kind": "측정",
                                    "content": ", ".join(sorted(banned)) or "없음", "where": f"`{cid}.scorecard.json`"})
        interp = interpretations.get(cid)
        if interp and interp.get("analysis"):
            rec = interp["analysis"].get("recommendation", {})
            verdict_entries.append({"cid": cid, "item": "권장이 칸에서 따라 나오는가", "kind": "추정",
                                    "content": rec.get("strategy") or "; ".join(f"{r['when']}: {r['strategy']}" for r in rec.get("regions", [])),
                                    "where": ", ".join(rec.get("based_on", []))})
            div = interp["analysis"].get("divergence", {})
            verdict_entries.append({"cid": cid, "item": "어긋남의 메커니즘", "kind": "추정",
                                    "content": div.get("mechanism", "")[:200],
                                    "where": "; ".join(cellref(r) for r in div.get("cells", []))})
    lines += section_verdict_sheet(verdict_entries)
    return "\n".join(lines) + "\n"


def write_charts(run_dir: Path) -> int:
    """조건마다 누적 분포 그림을 하나씩 쓴다. report.md 가 상대 경로로 건다."""
    drawn = 0
    for path in sorted(run_dir.glob("*.scorecard.json")):
        scorecard = read_json(path) or {}
        cells = scorecard.get("cells", [])
        conditions = sorted({(c["cell"]["arrival_rate"], c["cell"]["group_size"]) for c in cells})
        for rate, group in conditions:
            same = [c for c in cells
                    if c["cell"]["arrival_rate"] == rate and c["cell"]["group_size"] == group]
            image = chart.svg(same, chart.condition_title(rate, group))
            if image:
                (run_dir / f"chart-{rate}-{group}.svg").write_text(image, encoding="utf-8")
                drawn += 1
    return drawn


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    run_dir = RUNS_DIR / args.run_id
    if not run_dir.exists():
        print(f"run 폴더가 없다: {run_dir}", file=sys.stderr)
        return 2
    text = render(run_dir)
    out = run_dir / "report.md"
    out.write_text(text, encoding="utf-8")
    drawn = write_charts(run_dir)
    print(f"{out} ({len(text.splitlines())}줄), 그림 {drawn}장")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
