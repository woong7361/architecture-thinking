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
from gates.sites import extract_sites, load_rules  # noqa: E402
from stages.scripts.payload import ALLOWED, check_blocking  # noqa: E402
from validate import check_axis_sync, check_scores_in_basis, validate_output  # noqa: E402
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

        # --- 사본 pom 에 의존성 넣기. 두 번째는 넣지 않는다.
        pom = ws / "pom.xml"
        check("pom: dependency inserted once", R.ensure_bench_dependency(pom) is True and R.ensure_bench_dependency(pom) is False)
        check("pom: dependency present", "bench-core" in pom.read_text(encoding="utf-8"))

        # --- 지점 추출기가 사본 기준 상대 경로를 낸다.
        rules = load_rules(R.RULES_DIR / "concurrency_sites.yaml")
        (ws / "src/main/java/demo/Locked.java").write_text(
            "package demo;\nimport jakarta.persistence.LockModeType;\nclass Locked { Object m = LockModeType.PESSIMISTIC_WRITE; }\n",
            encoding="utf-8")
        sites = extract_sites([ws / "src/main/java"], rules, ws)
        check("sites: extractor finds a lock_mode site with a workspace-relative path",
              any(s["rule"] == "lock_mode" and s["site"].startswith("src/main/java/demo/Locked.java:") for s in sites),
              json.dumps(sites, ensure_ascii=False))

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

    print()
    if FAILURES:
        print(f"{len(FAILURES)}개 실패: {FAILURES}")
        return 1
    print("리허설 전부 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
