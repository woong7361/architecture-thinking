"""게이트 리허설. 파이프라인을 붙이기 전에 양방향으로 고정한다.

맞는 입력이 통과하고, 규칙마다 그 규칙만 깨뜨린 입력이 그 규칙으로만 탈락하는지 본다. LLM 을 부르지 않는다.

사용법:
    python tests/run_tests.py
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "pipeline"))

from gates.coordinates import check_evidence, check_location  # noqa: E402
from gates.discovery import merge_sessions  # noqa: E402
from gates.interpretation import (  # noqa: E402
    EMPTY_REASONS, check_all as check_interpretation, check_empty_cells, compact_scorecard,
)
from gates.sites import extract_sites, load_rules  # noqa: E402
from stages.scripts.payload import ALLOWED, check_blocking  # noqa: E402
from validate import check_axis_sync, check_axis_sync_flat, check_scores_in_basis, validate_output  # noqa: E402
import runner as R  # noqa: E402
import yaml  # noqa: E402

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    print(f"{status}  {name}" + (f"  — {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(name)


def rules_of(result: dict | list) -> list[str]:
    items = result["violations"] if isinstance(result, dict) else result
    return sorted({v["rule"] for v in items})


def fixture_gate(output, workspace, expected):
    """좌표와 인용은 다른 검사가 보므로, 변형 출처와 관련된 위반만 골라 돌려준다."""
    noise = {"coordinate_absent", "quote_mismatch", "file_missing", "schema_violation"}
    return [v for v in R.fixture_file_gates(output, workspace, "cand-01", expected) if v["rule"] not in noise]


JAVA = """package demo;

public class Counter {
    private int value;

    public void bump() {
        int current = value;
        value = current + 1;
    }
}
"""

VALID_CANDIDATE = {
    "path": "src/main/java/demo/Counter.java",
    "method": "bump",
    "lines": [6, 9],
    "kind": "read_modify_write",
    "resource": "Counter.value 필드 하나",
    "evidence": [{"path": "src/main/java/demo/Counter.java", "lines": [7, 8],
                  "quote": "int current = value;\n        value = current + 1;"}],
    "why": "두 호출이 같은 값을 읽고 각자 1을 더해 쓰면 한 번의 증가가 사라진다",
}


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "ws"
        (ws / "src/main/java/demo").mkdir(parents=True)
        (ws / "src/main/java/demo/Counter.java").write_text(JAVA, encoding="utf-8")
        (ws / "pom.xml").write_text("<project>\n  <dependencies>\n  </dependencies>\n</project>\n", encoding="utf-8")

        # --- 스키마. 맞는 산출은 지나고, 선언 밖 필드는 역할 침범으로 갈린다.
        valid = {"candidates": [VALID_CANDIDATE]}
        check("schema: valid discover output passes", not validate_output(valid, "discover_output.schema.json")["violations"])
        breach = copy.deepcopy(valid)
        breach["candidates"][0]["confidence"] = 0.9
        check("schema: confidence field is a role breach",
              rules_of(validate_output(breach, "discover_output.schema.json")) == ["role_breach"])
        broken = copy.deepcopy(valid)
        del broken["candidates"][0]["evidence"]
        check("schema: missing evidence is a schema violation",
              rules_of(validate_output(broken, "discover_output.schema.json")) == ["schema_violation"])

        # --- 좌표 게이트. 양방향.
        check("coordinates: real quote passes", check_evidence("c", VALID_CANDIDATE["evidence"], ws) == [])
        check("coordinates: target location passes", check_location("c", "target", VALID_CANDIDATE, ws) == [])
        wrong_lines = [{"path": "src/main/java/demo/Counter.java", "lines": [1, 2], "quote": "int current = value;"}]
        check("coordinates: quote outside its lines fails as quote_mismatch",
              rules_of(check_evidence("c", wrong_lines, ws)) == ["quote_mismatch"])
        altered = [{"path": "src/main/java/demo/Counter.java", "lines": [7, 8], "quote": "int current = value + 1;"}]
        check("coordinates: altered quote fails", rules_of(check_evidence("c", altered, ws)) == ["quote_mismatch"])
        missing = [{"path": "src/main/java/demo/Nope.java", "lines": [1, 1], "quote": "x"}]
        check("coordinates: missing file fails as coordinate_absent",
              rules_of(check_evidence("c", missing, ws)) == ["coordinate_absent"])
        escape = [{"path": "../outside.java", "lines": [1, 1], "quote": "x"}]
        check("coordinates: path outside workspace fails", rules_of(check_evidence("c", escape, ws)) == ["coordinate_absent"])
        out_of_range = {"path": "src/main/java/demo/Counter.java", "lines": [5, 99]}
        check("coordinates: line range beyond file fails",
              rules_of(check_location("c", "t", out_of_range, ws)) == ["coordinate_absent"])
        long_file = ws / "src/main/java/demo/Long.java"
        long_file.write_text("\n".join(f"// line {i}" for i in range(1, 301)) + "\n", encoding="utf-8")
        check("coordinates: a wide out_of_scope range is a location, not a quote, and passes",
              check_location("c", "spec.out_of_scope[0]", {"path": "src/main/java/demo/Long.java", "lines": [10, 250]}, ws) == [])
        wide_quote = [{"path": "src/main/java/demo/Long.java", "lines": [10, 250], "quote": "// line 10"}]
        check("coordinates: a quote over 40 lines still fails",
              rules_of(check_evidence("c", wide_quote, ws)) == ["coordinate_absent"])
        crlf = ws / "src/main/java/demo/Crlf.java"
        crlf.write_bytes(JAVA.replace("\n", "\r\n").encode("utf-8"))
        crlf_ev = [{"path": "src/main/java/demo/Crlf.java", "lines": [7, 8], "quote": "int current = value;\n        value = current + 1;"}]
        check("coordinates: CRLF file still matches an LF quote", check_evidence("c", crlf_ev, ws) == [])

        # --- 세션 병합. 일치 수 내림차순, 상한, 잘린 후보.
        a = dict(VALID_CANDIDATE)
        b = dict(VALID_CANDIDATE, method="other", lines=[20, 25])
        c = dict(VALID_CANDIDATE, path="src/main/java/demo/Third.java", lines=[3, 4])
        merged = merge_sessions([{"candidates": [a, b]}, {"candidates": [a, c]}, {"candidates": [a]}], cap=2)
        ids = [(x["id"], x["agreement"], x["method"], x["path"]) for x in merged["candidates"]]
        check("merge: agreement counts and order", [x[1] for x in ids] == [3, 1] and ids[0][2] == "bump",
              str(ids))
        check("merge: cap cuts the rest and keeps them", len(merged["cut"]) == 1 and merged["cut"][0]["agreement"] == 1)
        check("merge: ids are sequential", [x["id"] for x in merged["candidates"] + merged["cut"]] == ["cand-01", "cand-02", "cand-03"])
        check("merge: lines widen to the union",
              merge_sessions([{"candidates": [dict(a, lines=[6, 8])]}, {"candidates": [dict(a, lines=[7, 9])]}], 5)
              ["candidates"][0]["lines"] == [6, 9])
        check("merge: output validates against candidates schema",
              not validate_output(merged, "candidates.schema.json")["violations"])

        # --- payload 차단.
        check("blocking: allowed keys leak nothing", check_blocking("discover", ["WORKSPACE_JSON", "SITES_JSON"]) == [])
        check("blocking: rubric leaks into discover", check_blocking("discover", ["WORKSPACE_JSON", "RUBRIC_JSON"]) == ["RUBRIC_JSON"])
        check("blocking: eval never receives critique prose",
              all("CRITIQUE" not in k for k in ALLOWED["eval"] + ALLOWED["fixture_eval"]))
        # 스코어카드는 측정값이라 정제가 받아도 된다. 받으면 안 되는 것은 채점자의 점수다.
        check("blocking: refine never receives the judge's scores",
              all(k not in ("EVAL_JSON", "SCORES_JSON", "FIXTURE_EVAL_JSON")
                  for k in ALLOWED["refine"] + ALLOWED["fixture_refine"])
              and "WEAK_AXES_JSON" in ALLOWED["refine"] and "WEAK_AXES_JSON" in ALLOWED["fixture_refine"])

        # --- 사본과 기준선. 되돌림이 실제로 일어나는지를 양방향으로 본다.
        import workspace as W  # noqa: E402

        pom = ws / "pom.xml"
        check("pom: dependency inserted once",
              W.ensure_bench_dependency(pom) is True and W.ensure_bench_dependency(pom) is False)
        check("pom: dependency present", "bench-core" in pom.read_text(encoding="utf-8"))

        run_root = Path(tmp) / "wsrun"
        run_root.mkdir()
        ws_copy, prepared = W.prepare(ws, run_root)
        check("baseline: the workspace copy is a git repo with one root commit",
              (ws_copy / ".git").is_dir() and len(prepared["baseline"]) == 40)
        check("baseline: the tree is clean right after the baseline", W.is_clean(ws_copy), str(W.changes(ws_copy)))
        check("baseline: the target's own .git is not copied", not (ws_copy / ".git" / "refs" / "heads" / "movi").exists()
              and prepared["files"] > 0)
        check("baseline: the pom fix is inside the baseline, not laid on top",
              "bench-core" in (ws_copy / "pom.xml").read_text(encoding="utf-8") and W.is_clean(ws_copy))

        before = W.paths_of(W.changes(ws_copy))
        laid = ws_copy / "src/test/java/demo/Laid.java"
        laid.parent.mkdir(parents=True, exist_ok=True)
        laid.write_text("package demo;\nclass Laid {}\n", encoding="utf-8")
        edited = ws_copy / "src/main/java/demo/Counter.java"
        edited.write_text(JAVA.replace("private int value;", "private int value; // edited"), encoding="utf-8")
        check("rollback: laying a new file and editing a tracked one makes the tree dirty", not W.is_clean(ws_copy))
        check("rollback: added_since sees what actually moved, not what was declared",
              W.added_since(ws_copy, before) == ["src/main/java/demo/Counter.java", "src/test/java/demo/Laid.java"],
              str(W.added_since(ws_copy, before)))
        check("rollback: the diff carries both the edit and the new file",
              "// edited" in W.diff(ws_copy) and "class Laid" in W.diff(ws_copy))

        reverted = W.revert(ws_copy, W.added_since(ws_copy, before))
        check("rollback: reverting leaves the tree clean", W.is_clean(ws_copy), str(W.changes(ws_copy)))
        check("rollback: the untracked file is gone and the tracked one is back",
              not laid.exists() and "// edited" not in edited.read_text(encoding="utf-8"))
        check("rollback: it reports what it reverted", len(reverted) == 2)
        built = ws_copy / "target/classes/demo/Counter.class"
        built.parent.mkdir(parents=True, exist_ok=True)
        built.write_bytes(b"\xca\xfe\xba\xbe")
        (ws_copy / "run.log").write_text("mvn output\n", encoding="utf-8")
        check("rollback: build output is not counted as laid on the baseline",
              "target/classes/demo/Counter.class" not in W.paths_of(W.changes(ws_copy))
              and "run.log" not in W.paths_of(W.changes(ws_copy)), str(W.changes(ws_copy)))
        check("rollback: the target's own ignore file is untouched",
              not (ws_copy / ".gitignore").exists() and (ws_copy / ".git/info/exclude").is_file())

        check("rollback: files that were in the baseline are untouched",
              (ws_copy / "pom.xml").exists() and (ws_copy / "src/main/java/demo/Counter.java").exists()
              and (ws_copy / "src/main/java/demo/Long.java").exists())

        again = ws_copy / "src/test/java/demo/Again.java"
        again.parent.mkdir(parents=True, exist_ok=True)
        again.write_text("package demo;\nclass Again {}\n", encoding="utf-8")
        check("rollback: revert_all clears everything",
              len(W.revert_all(ws_copy)) == 1 and W.is_clean(ws_copy))
        again, reused = W.prepare(ws, run_root)
        check("baseline: preparing twice reuses the workspace rather than recreating it",
              reused["reused"] is True and reused["baseline"] == prepared["baseline"])

        blocked_root = Path(tmp) / "wsblocked"
        blocked_root.mkdir()
        _, blocked = W.prepare(ws, blocked_root, ["Locked.java"])
        check("baseline: exclusion keeps the blocked list and nothing remains",
              blocked["excluded"] == ["Locked.java"] and blocked["still_present"] == []
              and not (blocked_root / "workspace/src/main/java/demo/Locked.java").exists())

        # --- 지점 추출기가 사본 기준 상대 경로를 낸다.
        rules = load_rules(R.RULES_DIR / "concurrency_sites.yaml")
        (ws / "src/main/java/demo/Locked.java").write_text(
            "package demo;\nimport jakarta.persistence.LockModeType;\nclass Locked { Object m = LockModeType.PESSIMISTIC_WRITE; }\n",
            encoding="utf-8")
        sites = extract_sites([ws / "src/main/java"], rules, ws)
        check("sites: extractor finds a lock_mode site with a workspace-relative path",
              any(s["rule"] == "lock_mode" and s["site"].startswith("src/main/java/demo/Locked.java:") for s in sites),
              json.dumps(sites, ensure_ascii=False))

        # --- 기대 전략. 추출기가 본 것에서 유도하고, 대응 없는 규칙은 어느 전략의 증거도 아니다.
        check("expected: a pessimistic lock site makes PESSIMISTIC expected",
              R.expected_strategies(sites, rules) == ["PESSIMISTIC"], str(R.expected_strategies(sites, rules)))
        (ws / "src/main/java/demo/Versioned.java").write_text(
            "package demo;\nimport jakarta.persistence.Version;\nclass Versioned { @Version long v; }\n",
            encoding="utf-8")
        both = R.expected_strategies(extract_sites([ws / "src/main/java"], rules, ws), rules)
        check("expected: a version column adds OPTIMISTIC", both == ["OPTIMISTIC", "PESSIMISTIC"], str(both))
        check("expected: a workspace with neither expects nothing",
              R.expected_strategies([{"rule": "transactional"}, {"rule": "retry_budget"}], rules) == [])
        check("expected: the rule-to-strategy map lives in the rules file, not the code",
              set(rules["strategy_evidence"]) and "strategy_evidence" not in open(
                  R.PIPELINE_DIR / "gates" / "sites.py", encoding="utf-8").read())

        # --- 명세 스키마.
        spec = {
            "candidate_id": "cand-01",
            "target": {"path": "src/main/java/demo/Counter.java", "method": "bump", "lines": [6, 9]},
            "resource": "Counter.value 필드 하나",
            "lock_key": "counter instance",
            "invariant": "호출 수만큼 value 가 증가한다",
            "invariant_check": "value == 호출 수",
            "key_index_changes": "counter instance",
            "evidence": VALID_CANDIDATE["evidence"],
            "out_of_scope": [],
            "instances_assumed": 1,
        }
        gen = {"spec": spec, "files": [{"path": "src/test/java/demo/CounterBenchTest.java", "role": "test"}],
               "test_class": "CounterBenchTest"}
        check("schema: fixture gen output passes", not validate_output(gen, "fixture_gen_output.schema.json")["violations"])
        gen_breach = copy.deepcopy(gen)
        gen_breach["spec"]["self_assessment"] = "맞다"
        check("schema: self_assessment in spec is a role breach",
              rules_of(validate_output(gen_breach, "fixture_gen_output.schema.json")) == ["role_breach"])

        # --- 변형의 출처. 신고와 실제 파일이 맞아야 하고, 하네스가 더한 것은 근거를 요구한다.
        target_src = copy.deepcopy(gen)
        target_src["spec"]["variant_sources"] = {"PESSIMISTIC": {"origin": "target", "calls": "Svc.lockThenSave"}}
        check("variant source: a target-sourced variant needs no added file",
              fixture_gate(target_src, ws, ["PESSIMISTIC"]) == [])
        check("variant source: an expected strategy with no declared source fails",
              rules_of(fixture_gate(gen, ws, ["PESSIMISTIC"])) == ["variant_source_absent"])
        harness_src = copy.deepcopy(target_src)
        harness_src["spec"]["variant_sources"]["PESSIMISTIC"] = {
            "origin": "harness", "calls": "LockedSubscribe.run", "same_work": "같은 조회와 같은 저장을 부른다"}
        check("variant source: claiming a harness implementation without the file fails",
              rules_of(fixture_gate(harness_src, ws, ["PESSIMISTIC"])) == ["variant_impl_missing"])
        impl = ws / "src/test/java/demo/LockedSubscribe.java"
        impl.parent.mkdir(parents=True, exist_ok=True)
        impl.write_text("package demo;\nclass LockedSubscribe {}\n", encoding="utf-8")
        with_impl = copy.deepcopy(harness_src)
        with_impl["files"].append({"path": "src/test/java/demo/LockedSubscribe.java", "role": "variant_impl"})
        check("variant source: a harness implementation with the file and a reason passes",
              fixture_gate(with_impl, ws, ["PESSIMISTIC"]) == [], str(fixture_gate(with_impl, ws, ["PESSIMISTIC"])))
        no_reason = copy.deepcopy(with_impl)
        del no_reason["spec"]["variant_sources"]["PESSIMISTIC"]["same_work"]
        check("variant source: a harness implementation without a reason fails",
              rules_of(fixture_gate(no_reason, ws, ["PESSIMISTIC"])) == ["same_work_absent"])
        unclaimed = copy.deepcopy(with_impl)
        unclaimed["spec"]["variant_sources"]["PESSIMISTIC"]["origin"] = "target"
        del unclaimed["spec"]["variant_sources"]["PESSIMISTIC"]["same_work"]
        check("variant source: an added implementation that nobody claims fails",
              rules_of(fixture_gate(unclaimed, ws, ["PESSIMISTIC"])) == ["variant_impl_unclaimed"])

        # --- 쓰기 범위. 측정 대상인 src/main 이 움직이면 탈락이다.
        check("write scope: test sources are inside the scope",
              R.outside_write_scope(["src/test/java/demo/A.java"], "c") == [])
        check("write scope: touching the measured code fails",
              rules_of(R.outside_write_scope(["src/main/java/demo/Counter.java", "pom.xml"], "c")) == ["write_scope"])
        check("write scope: it names every offending path",
              len(R.outside_write_scope(["src/main/java/demo/Counter.java", "pom.xml"], "c")) == 2)

        # --- 채점 자산. 루브릭 축과 스키마 축이 같고, 근거에 섞인 점수는 역할 침범이다.
        fixture_rubric = yaml.safe_load((R.RUBRICS_DIR / "fixture.rubric.yaml").read_text(encoding="utf-8"))
        check("judge: fixture rubric axes match the eval schema",
              not check_axis_sync(fixture_rubric, "fixture_eval_output.schema.json")["violations"])
        drifted = copy.deepcopy(fixture_rubric)
        drifted["axes"].append({"id": "extra", "floor": 1, "boxes": {}, "measures": "x"})
        check("judge: an extra rubric axis is reported as drift",
              rules_of(check_axis_sync(drifted, "fixture_eval_output.schema.json")) == ["judge_asset_drift"])
        evaluation = {"items": [{"id": "cand-01", "axes": {
            "invariant_meaning": {"box": 3, "basis": "evidence 의 주석이 '같은 조건의 활성 신청은 하나' 라고 적는다"},
            "boundary": {"box": 4, "basis": "ACCESS_SITES_JSON 의 좌표 2개가 모두 invoke 경로 안이다"},
            "key_scope": {"box": 3, "basis": "key() 가 네 열을 모두 이어 붙인다"}}}]}
        check("judge: valid eval output passes", not validate_output(evaluation, "fixture_eval_output.schema.json")["violations"])
        check("judge: clean basis has no score", not check_scores_in_basis(evaluation)["violations"])
        scored = copy.deepcopy(evaluation)
        scored["items"][0]["axes"]["boundary"]["basis"] = "두 좌표가 안에 있으니 4점이다"
        check("judge: score inside basis is a role breach", rules_of(check_scores_in_basis(scored)) == ["role_breach"])
        total = copy.deepcopy(evaluation)
        total["items"][0]["total"] = 10
        check("judge: total field is a role breach",
              rules_of(validate_output(total, "fixture_eval_output.schema.json")) == ["role_breach"])
        weak = R.weak_axes({"items": [{"id": "cand-01", "axes": {
            "invariant_meaning": {"box": 2, "basis": "x" * 20}, "boundary": {"box": 4, "basis": "x" * 20},
            "key_scope": {"box": 3, "basis": "x" * 20}}}]}, fixture_rubric)
        check("judge: weak axes lists only the axes below floor", [w["axis"] for w in weak] == ["invariant_meaning"])
        check("judge: weak axes carry conditions, not scores", weak and "box" not in weak[0] and "boxes" in weak[0])

        # --- 접근 지점 분모. 반론의 문장은 들어가지 않는다.
        spec = {"target": {"path": "src/main/java/demo/Counter.java"}, "evidence": []}
        missed = [{"path": "src/main/java/demo/Other.java", "lines": [3, 4], "why_same_resource": "같은 필드를 쓴다"}]
        extractor = [{"site": "src/main/java/demo/Counter.java:7", "rule": "x", "api": "y"},
                     {"site": "src/main/java/demo/Elsewhere.java:1", "rule": "x", "api": "y"}]
        access = R.access_sites_block(spec, missed, extractor)
        check("access sites: critique coordinates plus extractor sites in spec files",
              [(a["path"], a["source"]) for a in access]
              == [("src/main/java/demo/Other.java", "critique"), ("src/main/java/demo/Counter.java", "extractor")])
        check("access sites: no critique prose leaks", all("why_same_resource" not in a for a in access))

        # --- 해석 게이트. 실측 스코어카드(경합 2, 충돌율 1.0, 여섯 전략)에 대고 양방향으로 본다.
        scorecard = json.loads((SKILL_ROOT / "tests" / "fixtures" / "scorecard-sample.json").read_text(encoding="utf-8"))
        cells = {c["cell"]["strategy"]: c for c in scorecard["cells"]}

        def ref(strategy, metric, group="latency_ms"):
            return {"strategy": strategy, "contention": 2, "conflict_rate": 1.0, "metric": metric,
                    "value": cells[strategy][group][metric.replace("wait_", "") if group == "wait_ms" else metric]}

        analysis = {
            "claims": [
                {"id": "claim-01", "sentence": "충돌율 1.0, 경합 2에서 비관적 락의 p50 이 낙관적 락의 p50 보다 작다",
                 "cells": [ref("PESSIMISTIC", "p50"), ref("OPTIMISTIC", "p50")]},
                {"id": "claim-02", "sentence": "같은 조건에서 Redis 락은 대기가 지연의 절반을 넘는다",
                 "cells": [ref("REDIS", "wait_share", "wait_ms")]},
            ],
            "recommendation": {"kind": "conditional",
                               "regions": [{"when": "충돌율 1.0, 경합 2", "strategy": "PESSIMISTIC"}],
                               "conditions": ["contention", "conflict_rate", "instances", "environment"],
                               "based_on": ["claim-01"]},
            "divergence": {"general_claim": "분산 락이 가장 안전하고 빠르다",
                           "cells": [ref("REDIS", "p95"), ref("SYNCHRONIZED", "p95")],
                           "mechanism": "Redis 락은 획득 대기가 왕복마다 쌓여 p95 가 JVM 안 락의 두 배에 가깝다",
                           "holds_when": "인스턴스가 둘 이상이면 JVM 안 락은 후보가 아니다"},
            "limits": ["단일 JVM 무대의 값이다", "이 하드웨어와 컨테이너의 값이다"],
        }
        check("interpretation: schema accepts a valid analysis", not validate_output(analysis, "analysis_output.schema.json")["violations"])
        check("interpretation: valid analysis passes the gates", check_interpretation(analysis, scorecard, None)["violations"] == [])

        wrong_value = copy.deepcopy(analysis)
        wrong_value["claims"][0]["cells"][0]["value"] = 9.9
        check("interpretation: rounded or wrong value fails as value_mismatch",
              rules_of(check_interpretation(wrong_value, scorecard, None)) == ["value_mismatch"])
        absent = copy.deepcopy(analysis)
        absent["claims"][0]["cells"][0]["contention"] = 10
        check("interpretation: unmeasured cell fails as cell_absent",
              rules_of(check_interpretation(absent, scorecard, None)) == ["cell_absent"])
        insufficient = copy.deepcopy(analysis)
        insufficient["claims"][0]["cells"][0]["metric"] = "p99"
        insufficient["claims"][0]["cells"][0]["value"] = None
        check("interpretation: withheld p99 fails as sample_insufficient",
              rules_of(check_interpretation(insufficient, scorecard, None)) == ["sample_insufficient"])
        none_rec = copy.deepcopy(analysis)
        none_rec["recommendation"]["regions"][0]["strategy"] = "NONE"
        check("interpretation: recommending NONE fails as disqualified_recommended",
              rules_of(check_interpretation(none_rec, scorecard, None)) == ["disqualified_recommended"])
        single = copy.deepcopy(analysis)
        single["recommendation"] = {"kind": "single", "strategy": "PESSIMISTIC", "conditions": [], "based_on": ["claim-01"]}
        check("interpretation: single pick without a profile fails as conditional_required",
              rules_of(check_interpretation(single, scorecard, None)) == ["conditional_required"])
        check("interpretation: single pick with a profile passes",
              check_interpretation(single, scorecard, {"contention": 3, "conflict_rate": 1.0, "instances": 1})["violations"] == [])
        check("interpretation: conditional with a profile fails as single_required",
              rules_of(check_interpretation(analysis, scorecard, {"instances": 1})) == ["single_required"])
        counter = R.counter_cells_block({"counter": [{"claim_id": "claim-01", "why": "x", "cells": [
            {"strategy": "PESSIMISTIC", "contention": 2, "conflict_rate": 1.0, "metric": "wait_share"},
            {"strategy": "PESSIMISTIC", "contention": 2, "conflict_rate": 1.0, "metric": "p99"},
            {"strategy": "PESSIMISTIC", "contention": 2, "conflict_rate": 1.0, "metric": "p50"},
            {"strategy": "REDIS", "contention": 10, "conflict_rate": 1.0, "metric": "p50"}]}]}, scorecard)
        check("interpretation: counter cells drop missing metrics, withheld percentiles and absent cells",
              counter == [{"claim_id": "claim-01", "cells": [
                  {"strategy": "PESSIMISTIC", "contention": 2, "conflict_rate": 1.0, "metric": "p50"}]}], str(counter))
        jvm = copy.deepcopy(single)
        jvm["recommendation"]["strategy"] = "SYNCHRONIZED"
        check("interpretation: JVM-local pick with two instances fails as jvm_local_recommended",
              rules_of(check_interpretation(jvm, scorecard, {"instances": 2})) == ["jvm_local_recommended"])
        no_div = copy.deepcopy(analysis)
        no_div["divergence"]["cells"] = []
        check("interpretation: empty divergence fails as divergence_absent",
              rules_of(check_interpretation(no_div, scorecard, None)) == ["divergence_absent"])
        compact = compact_scorecard(scorecard)
        check("interpretation: compact scorecard drops histograms and lists disqualified",
              all("histogram" not in c["latency_ms"] for c in compact["cells"]) and compact["disqualified"] == ["NONE"])

        # --- 빈 칸 게이트. 이유는 닫힌 목록이어야 하고 추출기 사실과 어긋나면 위반이다.
        covered = {"coverage": {"expected": 2, "measured": 1, "empty": 1, "covered": True}, "cells": [], "empty": []}
        absent = dict(covered, empty=[{"strategy": "PESSIMISTIC", "contention": 2, "conflict_rate": 1.0,
                                       "code": "ABSENT_IN_TARGET", "detail": "no variant"}])
        check("empty cells: absent is accepted when the extractor saw nothing",
              check_empty_cells(absent, []) == [])
        check("empty cells: absent contradicts the extractor's finding",
              rules_of(check_empty_cells(absent, ["PESSIMISTIC"])) == ["empty_contradicts_evidence"])
        check("empty cells: a free-text reason is outside the closed list",
              rules_of(check_empty_cells(dict(covered, empty=[dict(absent["empty"][0], code="변형이 없다")]), []))
              == ["empty_reason_unknown"])
        check("empty cells: a time limit is accepted even for an expected strategy",
              check_empty_cells(dict(covered, empty=[dict(absent["empty"][0], code="TIME_LIMIT")]),
                                ["PESSIMISTIC"]) == [])
        check("empty cells: an uncovered grid is a violation",
              rules_of(check_empty_cells({"coverage": {"expected": 4, "measured": 1, "empty": 1,
                                                       "covered": False}}, [])) == ["coverage_gap"])
        enum_source = (R.BENCH_CORE_DIR / "src/main/java/com/thinking/bench/EmptyReason.java").read_text(encoding="utf-8")
        check("empty cells: the closed list matches the library's enum",
              all(f"    {name}" in enum_source for name in EMPTY_REASONS)
              and enum_source.count("    ABSENT_IN_TARGET") == 1
              and len([line for line in enum_source.splitlines()
                       if line.strip().rstrip(",").isupper() and line.strip()]) == len(EMPTY_REASONS),
              str(EMPTY_REASONS))

        interpretation_rubric = yaml.safe_load((R.RUBRICS_DIR / "interpretation.rubric.yaml").read_text(encoding="utf-8"))
        check("judge: interpretation rubric axes match the eval schema",
              not check_axis_sync_flat(interpretation_rubric, "interpretation_eval_output.schema.json")["violations"])
        evaluation = {"inference": [{"claim_id": "claim-01", "box": 3, "basis": "이웃 칸이 없어 인용 칸만으로 같은 방향이다"},
                                    {"claim_id": "claim-02", "box": 2, "basis": "wait_share 0.51 은 결론을 받치지만 이웃이 없다"}],
                      "scope": {"box": 4, "basis": "네 조건이 구역 서술에 모두 반영됐다"},
                      "divergence": {"box": 3, "basis": "wait_p95 13.35 가 메커니즘을 보여 준다"}}
        check("judge: valid interpretation eval passes", not validate_output(evaluation, "interpretation_eval_output.schema.json")["violations"])
        weak = R.interpretation_weak_axes(evaluation, interpretation_rubric)
        check("judge: inference below floor on one claim is reported with the claim id",
              [w["axis"] for w in weak] == ["inference"] and weak[0]["claims"] == ["claim-02"])
        check("judge: score in a flat basis is a role breach",
              rules_of(check_scores_in_basis({"scope": {"box": 4, "basis": "네 조건이 있어 4점"}})) == ["role_breach"])

        # --- 모델에 주는 스키마. 다른 파일 참조가 남아 있으면 모델은 그 필드를 모른다.
        from validate import inline_refs  # noqa: E402
        inlined = inline_refs("fixture_gen_output.schema.json")
        text_inlined = json.dumps(inlined)
        check("schema: inlined fixture_gen schema has no cross-file $ref",
              ".schema.json#" not in text_inlined and "fixture_spec.schema.json" not in text_inlined)
        check("schema: inlined schema carries the spec's required fields",
              "candidate_id" in text_inlined and "invariant_check" in text_inlined and "quote" in text_inlined)
        from jsonschema import Draft202012Validator  # noqa: E402
        check("schema: inlined schema still accepts the valid gen output",
              not list(Draft202012Validator(inlined).iter_errors(gen)))
        check("schema: inlined candidates schema resolves evidence",
              "quote" in json.dumps(inline_refs("candidates.schema.json")))

        # --- 리포트. 가짜 run 폴더를 만들어 다섯 절이 다 나오는지 본다.
        import report as REPORT  # noqa: E402
        run_dir = Path(tmp) / "run"
        run_dir.mkdir()
        (run_dir / "ledger.jsonl").write_text(
            json.dumps({"at": "t", "kind": "run", "source": "src", "workspace": "ws", "sites": 3}) + "\n"
            + json.dumps({"at": "t", "kind": "gate", "stage": "fixture_gen", "candidate": "cand-01", "iteration": 1,
                          "status": "PASS", "violations": []}) + "\n", encoding="utf-8")
        merged_for_report = merge_sessions([{"candidates": [a]}, {"candidates": [a]}, {"candidates": []}], 5)
        (run_dir / "candidates.json").write_text(json.dumps(merged_for_report, ensure_ascii=False), encoding="utf-8")
        (run_dir / "cand-01.fixture.json").write_text(json.dumps({
            "candidate_id": "cand-01", "status": "READY", "iteration": 1, "spec": spec,
            "files": gen["files"], "test_class": "CounterBenchTest",
            "gates": [{"gate": "sequential", "status": "PASS", "detail": "ok"}],
            "eval": {"items": [{"id": "cand-01", "axes": {
                "invariant_meaning": {"box": 3, "basis": "x" * 20}, "boundary": {"box": 4, "basis": "y" * 20},
                "key_scope": {"box": 3, "basis": "z" * 20}}}]}}, ensure_ascii=False), encoding="utf-8")
        (run_dir / "cand-01.scorecard.json").write_text(json.dumps(scorecard), encoding="utf-8")
        (run_dir / "cand-01.interpretation.json").write_text(json.dumps({
            "candidate_id": "cand-01", "status": "READY", "iteration": 1, "analysis": analysis,
            "eval": evaluation, "counter": []}, ensure_ascii=False), encoding="utf-8")
        text = REPORT.render(run_dir)
        check("report: warning line is at the top", REPORT.WARNING in text.splitlines()[2])
        for heading in ("## run 요약", "### cand-01", "#### 발견", "#### 픽스처", "#### 스코어카드", "#### 해석", "## 판정 시트"):
            check(f"report: has section {heading}", heading in text)
        check("report: scorecard table lists every strategy", all(s in text for s in cells))
        check("report: histogram sparkline present", "n=200" in text and "█" in text)
        check("report: ranking marks NONE as disqualified", "NONE (실격. 불변식 위반)" in text)
        check("report: verdict sheet separates measured from inferred", "| 측정 |" in text and "| 추정 |" in text)

    print()
    if FAILURES:
        print(f"{len(FAILURES)}개 실패: {FAILURES}")
        return 1
    print("리허설 전부 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
