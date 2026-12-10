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
from gates.compression import check_all as check_compression, columns_of  # noqa: E402
from gates.discovery import apply_cap, bare_method, merge_sessions  # noqa: E402
from gates.interpretation import (  # noqa: E402
    EMPTY_REASONS, check_all as check_interpretation, check_empty_cells, compact_scorecard,
)
from gates.sites import extract_sites, load_rules  # noqa: E402
from stages.scripts.payload import ALLOWED, TERMS_FILE, check_blocking, read_prompt  # noqa: E402
from validate import (  # noqa: E402
    check_axis_sync, check_axis_sync_layered, check_scores_in_basis, validate_output,
)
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

        # --- 세션 병합. 자리 단위로 합치고 일치 수를 붙인다. 상한은 압축 뒤에 걸린다.
        a = dict(VALID_CANDIDATE)
        b = dict(VALID_CANDIDATE, method="other", lines=[20, 25])
        c = dict(VALID_CANDIDATE, path="src/main/java/demo/Third.java", lines=[3, 4])
        merged = merge_sessions([{"candidates": [a, b]}, {"candidates": [a, c]}, {"candidates": [a]}])
        ids = [(x["id"], x["agreement"], x["method"], x["path"]) for x in merged["candidates"]]
        check("merge: agreement counts and order", [x[1] for x in ids] == [3, 1, 1] and ids[0][2] == "bump",
              str(ids))
        check("merge: ids are sequential",
              [x["id"] for x in merged["candidates"]] == ["cand-01", "cand-02", "cand-03"])
        check("merge: lines widen to the union",
              merge_sessions([{"candidates": [dict(a, lines=[6, 8])]}, {"candidates": [dict(a, lines=[7, 9])]}])
              ["candidates"][0]["lines"] == [6, 9])
        check("merge: output validates against candidates schema",
              not validate_output(merged, "candidates.schema.json")["violations"])

        # 표기가 섞여도 같은 자리는 한 항목이다. 정규화하지 않으면 일치 수가 실제보다 작게 기록된다.
        check("merge: a bare method name is the same site as a qualified one", bare_method("Type.bump") == "bump")
        mixed = merge_sessions([{"candidates": [a]},
                                {"candidates": [dict(a, method="Demo.bump")]},
                                {"candidates": [dict(a, method="bump")]}])
        check("merge: mixed method spellings merge into one site",
              len(mixed["candidates"]) == 1 and mixed["candidates"][0]["agreement"] == 3,
              str([(x["method"], x["agreement"]) for x in mixed["candidates"]]))
        # 한 세션이라도 락이 없는 자리로 봤으면 그렇게 둔다.
        check("merge: an unlocked reading wins over a locked one",
              merge_sessions([{"candidates": [dict(a, kind="existing_lock")]},
                              {"candidates": [dict(a, kind="read_modify_write")]}]
                             )["candidates"][0]["kind"] == "read_modify_write")

        # --- 상한. 동률이면 락이 없는 자리를 앞세운다. 파일 이름 알파벳으로 떨어지지 않게 한다.
        locked = {"id": "cand-01", "agreement": 2, "kind": "existing_lock",
                  "path": "src/main/java/demo/AaaService.java", "method": "lock"}
        unlocked = {"id": "cand-02", "agreement": 2, "kind": "read_modify_write",
                    "path": "src/main/java/demo/ZzzService.java", "method": "save"}
        picked = apply_cap({"sessions": 3}, [locked, unlocked], cap=1)
        check("cap: an unlocked site wins a tie against an alphabetically earlier locked one",
              [x["id"] for x in picked["candidates"]] == ["cand-02"]
              and [x["id"] for x in picked["cut"]] == ["cand-01"],
              str([x["id"] for x in picked["candidates"]]))
        check("cap: agreement still outranks kind",
              [x["id"] for x in apply_cap({"sessions": 3}, [dict(locked, agreement=3), unlocked], cap=1)
               ["candidates"]] == ["cand-01"])

        # --- 압축. 받은 후보를 하나도 흘리지 않는지, 묶음의 선언이 서로 맞는지.
        pool = [{"id": "cand-01"}, {"id": "cand-02"}, {"id": "cand-03"}]
        sound = {
            "groups": [{"lead": "cand-01", "members": ["cand-01", "cand-03"],
                        "invariant": "한 사용자의 활성 신청은 최대 하나다",
                        "identifying_columns": "user_id, slot_id", "lock_key": "user_id, slot_id",
                        "evidence": [{"path": "src/main/java/demo/Counter.java", "lines": [7, 8],
                                      "quote": "int current = value;"}]}],
            "pruned": [{"candidate_id": "cand-02", "reason": "위험이 진행 막힘이라 데이터 조건이 아니다",
                        "where": {"path": "src/main/java/demo/Demo.java", "lines": [1, 2]}}],
        }
        check("compress: a sound compression passes", not check_compression(sound, pool)["violations"],
              str(rules_of(check_compression(sound, pool))))
        check("compress: output validates against its schema",
              not validate_output(sound, "compress_output.schema.json")["violations"])
        check("compress: a candidate in neither place fails as candidate_dropped",
              rules_of(check_compression(
                  {"groups": sound["groups"], "pruned": []}, pool)) == ["candidate_dropped"])
        check("compress: a candidate in two places fails as candidate_twice",
              "candidate_twice" in rules_of(check_compression(
                  {"groups": [dict(sound["groups"][0], members=["cand-01", "cand-02", "cand-03"])],
                   "pruned": sound["pruned"]}, pool)))
        check("compress: a lead outside its members fails as lead_not_member",
              "lead_not_member" in rules_of(check_compression(
                  {"groups": [dict(sound["groups"][0], lead="cand-03", members=["cand-01"])],
                   "pruned": sound["pruned"]}, pool)))
        check("compress: an unknown candidate number fails as candidate_unknown",
              "candidate_unknown" in rules_of(check_compression(
                  {"groups": [dict(sound["groups"][0], members=["cand-01", "cand-09"])],
                   "pruned": sound["pruned"]}, pool)))
        check("compress: a key missing an identifying column fails as key_misses_columns",
              rules_of(check_compression(
                  {"groups": [dict(sound["groups"][0], lock_key="user_id")],
                   "pruned": sound["pruned"]}, pool)) == ["key_misses_columns"])
        check("compress: a wider key is not a violation here",
              not check_compression(
                  {"groups": [dict(sound["groups"][0], lock_key="user_id, slot_id, tenant_id")],
                   "pruned": sound["pruned"]}, pool)["violations"])
        check("compress: an exception without a source fails as exception_unsourced",
              rules_of(check_compression(
                  {"groups": [dict(sound["groups"][0], exception="끝난 신청은 세지 않는다")],
                   "pruned": sound["pruned"]}, pool)) == ["exception_unsourced"])
        check("compress: columns are read off a prose list",
              columns_of("user_id, court_id, play_date, time_slot") ==
              ["user_id", "court_id", "play_date", "time_slot"])
        # 표기만 다른 같은 열을 다른 열로 세면, 같은 넷을 적어 놓고도 탈락한다.
        check("compress: a table-qualified column is the same column",
              columns_of("alert_subscriptions.user_id, alert_subscriptions.court_id")
              == ["user_id", "court_id"])
        check("compress: a qualified key still covers unqualified identifying columns",
              not check_compression(
                  {"groups": [dict(sound["groups"][0],
                                   identifying_columns="t.user_id, t.slot_id", lock_key="user_id, slot_id")],
                   "pruned": sound["pruned"]}, pool)["violations"])

        # 통과 등급에 못 미친 묶음은 고치지 않고 버린다. 판정 불가와 미채점도 버린다.
        compress_rubric = yaml.safe_load((R.RUBRICS_DIR / "compress.rubric.yaml").read_text(encoding="utf-8"))
        check("judge: compress rubric axes match the eval schema",
              not check_axis_sync(compress_rubric, "compress_eval_output.schema.json")["violations"])
        three = {"groups": [{"lead": "cand-01", "members": ["cand-01"], "invariant": "x" * 12,
                             "identifying_columns": "a", "lock_key": "a", "evidence": []},
                            {"lead": "cand-02", "members": ["cand-02"], "invariant": "y" * 12,
                             "identifying_columns": "a", "lock_key": "a", "evidence": []},
                            {"lead": "cand-03", "members": ["cand-03"], "invariant": "z" * 12,
                             "identifying_columns": "a", "lock_key": "a", "evidence": []}],
                 "pruned": []}
        verdicts = {"items": [{"id": "cand-01", "axes": {"invariant_meaning": {"box": 3, "basis": "b" * 20}}},
                              {"id": "cand-02", "axes": {"invariant_meaning": {"box": 1, "basis": "b" * 20}}},
                              {"id": "cand-03", "axes": {"invariant_meaning": {"box": 4, "basis": "b" * 20}},
                               "unreadable": ["src/main/java/demo/Gone.java"]}]}
        check("judge: compress eval validates against its schema",
              not validate_output(verdicts, "compress_eval_output.schema.json")["violations"])
        survivors, dropped = R.compress_survivors(three, verdicts, compress_rubric)
        check("compress: a group below the floor is dropped, not refined",
              [g["lead"] for g in survivors] == ["cand-01"]
              and [(d["lead"], d["why"]) for d in dropped] == [("cand-02", "below_floor"),
                                                               ("cand-03", "unmeasured")],
              str([(d["lead"], d["why"]) for d in dropped]))
        check("compress: an unscored group is dropped",
              R.compress_survivors(three, {"items": verdicts["items"][:1]}, compress_rubric)[1][0]["why"]
              == "unscored")

        # 확정된 불변식이 후보에 실려 픽스처 단계로 간다.
        carried = R.confirmed_candidate({"id": "cand-01", "path": "p", "method": "m"},
                                        dict(three["groups"][0], exception="예외",
                                             exception_evidence=[{"path": "p", "lines": [1, 1], "quote": "q"}]))
        check("compress: the confirmed invariant rides on the candidate",
              carried["invariant"] == "x" * 12 and carried["lock_key"] == "a"
              and carried["exception"] == "예외" and carried["invariant_evidence"] == [])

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

        # 스코어카드의 블록이 하나도 빠지지 않고 해석에 전달되는지 본다. 빠지면 해석이 그 값을 비었다고 적는다.
        full = json.loads((SKILL_ROOT / "tests" / "fixtures" / "scorecard-sample.json").read_text(encoding="utf-8"))
        compact = compact_scorecard(full)
        missing = sorted(set(full["cells"][0]) - set(compact["cells"][0]))
        check("compact: every scorecard block reaches the interpretation", missing == [], str(missing))

        # 모델에게 주는 스키마 사본은 선언이 바뀌면 같이 바뀌어야 한다. 두면 옛 형식으로 답하게 된다.
        import validate as V  # noqa: E402

        stale_dir = Path(tmp) / "_schemas"
        stale_dir.mkdir()
        stale = stale_dir / "interpretation_eval_output.schema.json"
        stale.write_text('{"title": "옛 사본"}', encoding="utf-8")
        R.write_json(stale, V.inline_refs("interpretation_eval_output.schema.json"))
        check("schema copy: the inlined copy tracks the declaration",
              json.loads(stale.read_text(encoding="utf-8")).get("required")
              == V.load_schema("interpretation_eval_output.schema.json").get("required"),
              str(json.loads(stale.read_text(encoding="utf-8")).get("required")))

        # --- 용어. 단계를 맡는 세션은 앞뒤 단계를 보지 못하므로, 프롬프트에 쓰인 말의 뜻이 그 프롬프트 안에 있어야 한다.
        prompts_dir = R.PROMPTS_DIR
        terms_text = (prompts_dir / TERMS_FILE).read_text(encoding="utf-8")
        stage_prompts = sorted(prompts_dir.glob("*.md"))
        stage_prompts = [p for p in stage_prompts if p.name != TERMS_FILE]

        check("terms: every stage has a prompt", {p.stem for p in stage_prompts} == set(ALLOWED),
              str({p.stem for p in stage_prompts} ^ set(ALLOWED)))
        check("terms: the glossary is prepended to every stage prompt",
              all(read_prompt(prompts_dir / f"{stage}.md").startswith(terms_text.rstrip()) for stage in ALLOWED))

        with tempfile.TemporaryDirectory() as bare:
            lone = Path(bare) / "discover.md"
            lone.write_text("x", encoding="utf-8")
            try:
                read_prompt(lone)
                missing_terms_refused = False
            except FileNotFoundError:
                missing_terms_refused = True
        check("terms: a prompt without the glossary is refused", missing_terms_refused)

        # 비유로 쓰던 말. 맥락을 모르는 세션은 뜻을 알 수 없으므로 프롬프트와 루브릭에 쓰지 않는다.
        BANNED = ("격자", "빨간불", "분모", "무대", "꼬리", "재료", "원장", "칸")
        shared_assets = stage_prompts + sorted((SKILL_ROOT / "pipeline" / "rubrics").glob("*.yaml"))
        used = {}
        for path in shared_assets:
            text = path.read_text(encoding="utf-8")
            hits = [word for word in BANNED if word in text]
            if hits:
                used[path.name] = hits
        check("terms: shared assets avoid the metaphors", not used, str(used))

        # 프롬프트가 쓰는 말은 용어 파일이 굵은 항목으로 정의한다. 정의가 사라지면 그 말도 쓸 수 없다.
        DEFINED = ("워크스페이스", "파일 위치", "임계 구역", "불변식", "락 키", "픽스처", "전략", "변형",
                   "측정 조건", "조건 좌표", "이웃 조건", "스코어카드", "게이트", "축", "등급", "통과 등급",
                   "판정 대상 목록", "판정 불가")
        check("terms: the glossary defines every shared term",
              all(f"**{word}**" in terms_text for word in DEFINED),
              str([w for w in DEFINED if f"**{w}**" not in terms_text]))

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
            "lock_section": {
                "held_work": "value 를 읽고 하나를 더해 다시 쓰는 구간 전체",
                "beyond_invariant": "없음",
                "acquisitions": [{"path": "src/main/java/demo/Counter.java", "lines": [6, 9],
                                  "note": "어댑터가 invoke 전체를 감싼다. 얻는 잠금은 이 하나뿐이다"}],
                "reversed_order_paths": [],
            },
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
        target_src["spec"]["variant_sources"] = {
            "PESSIMISTIC": {"origin": "target", "calls": "Svc.lockThenSave", "extra_work": "없음"}}
        check("variant source: a target-sourced variant needs no added file",
              fixture_gate(target_src, ws, ["PESSIMISTIC"]) == [])
        check("variant source: an expected strategy with no declared source fails",
              rules_of(fixture_gate(gen, ws, ["PESSIMISTIC"])) == ["variant_source_absent"])
        harness_src = copy.deepcopy(target_src)
        harness_src["spec"]["variant_sources"]["PESSIMISTIC"] = {
            "origin": "harness", "calls": "LockedSubscribe.run", "same_work": "같은 조회와 같은 저장을 부른다",
            "extra_work": "없음"}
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

        # --- 등가성. 전략마다 더 하는 일을 신고하지 않으면 같은 조건의 숫자를 나란히 놓을 수 없다.
        no_extra = copy.deepcopy(target_src)
        del no_extra["spec"]["variant_sources"]["PESSIMISTIC"]["extra_work"]
        check("equivalence: a variant without extra_work fails as extra_work_absent",
              rules_of(fixture_gate(no_extra, ws, ["PESSIMISTIC"])) == ["extra_work_absent"])
        unmetered = copy.deepcopy(target_src)
        unmetered["spec"]["variant_sources"]["PESSIMISTIC"]["extra_work"] = "행을 먼저 잠그는 왕복이 하나 늘어난다"
        check("equivalence: declared extra work without a metric fails as extra_work_metric_absent",
              rules_of(fixture_gate(unmetered, ws, ["PESSIMISTIC"])) == ["extra_work_metric_absent"])
        metered = copy.deepcopy(unmetered)
        metered["spec"]["variant_sources"]["PESSIMISTIC"]["extra_work_metric"] = "latency_ms 의 하위 구간"
        check("equivalence: extra work with a metric passes",
              fixture_gate(metered, ws, ["PESSIMISTIC"]) == [],
              str(fixture_gate(metered, ws, ["PESSIMISTIC"])))

        # --- 구간 모양. 신고한 잠금 위치는 실재해야 한다. 구간의 길이는 보지 않는다.
        moved = copy.deepcopy(target_src)
        moved["spec"]["lock_section"]["acquisitions"] = [
            {"path": "src/main/java/demo/Gone.java", "lines": [1, 2], "note": "없는 파일"}]
        check("section: an acquisition at a missing location fails as coordinate_absent",
              "coordinate_absent" in rules_of(R.fixture_file_gates(moved, ws, "cand-01", ["PESSIMISTIC"])))
        reversed_ok = copy.deepcopy(target_src)
        reversed_ok["spec"]["lock_section"]["reversed_order_paths"] = [
            {"path": "src/main/java/demo/Counter.java", "lines": [6, 9],
             "reason": "같은 두 잠금을 반대 순서로 얻는 경로다"}]
        check("section: a reversed-order path at a real location passes",
              fixture_gate(reversed_ok, ws, ["PESSIMISTIC"]) == [],
              str(fixture_gate(reversed_ok, ws, ["PESSIMISTIC"])))
        long_section = copy.deepcopy(target_src)
        long_section["spec"]["lock_section"]["beyond_invariant"] = "알림 발송 호출이 잠금 안에 들어 있다"
        check("section: a long held section is declared, not failed",
              fixture_gate(long_section, ws, ["PESSIMISTIC"]) == [])

        # --- 빌드 실패의 원인. 기준은 그 회차에 모델이 쓴 파일 목록이다.
        mine = ["src/test/java/demo/CounterBenchTest.java"]
        own_fault = ("[ERROR] COMPILATION ERROR\n"
                     "[ERROR] /C:/run/workspace/src/test/java/demo/CounterBenchTest.java:[12,30] cannot find symbol")
        check("build: a broken file the model wrote is a compile violation",
              R.classify_build_failure(own_fault, mine)[:2] == ("compile", "violation"),
              str(R.classify_build_failure(own_fault, mine)))
        not_own = ("[ERROR] COMPILATION ERROR\n"
                   "[ERROR] /C:/run/workspace/src/main/java/demo/Counter.java:[17,44] unclosed string literal")
        check("build: a broken file the model never wrote is unmeasured, not a violation",
              R.classify_build_failure(not_own, mine)[:2] == ("unmeasured", "unmeasured"),
              str(R.classify_build_failure(not_own, mine)))
        check("build: the unmeasured reason names the file the model cannot fix",
              "Counter.java" in R.classify_build_failure(not_own, mine)[2])
        # 경로 접두사로 가르면 놓치는 경우. 대상에 원래 있던 테스트도 src/test 아래에 있다.
        theirs = ("[ERROR] COMPILATION ERROR\n"
                  "[ERROR] /C:/run/workspace/src/test/java/demo/PreexistingTest.java:[3,26] cannot access demo.Lib")
        check("build: a pre-existing test under the write scope is still not the model's fault",
              R.classify_build_failure(theirs, mine)[:2] == ("unmeasured", "unmeasured"),
              str(R.classify_build_failure(theirs, mine)))
        mixed = own_fault + "\n[ERROR] /C:/run/workspace/src/main/java/demo/Counter.java:[17,44] unclosed string literal"
        check("build: one file the model never wrote makes the whole build unmeasured",
              R.classify_build_failure(mixed, mine)[:2] == ("unmeasured", "unmeasured"))
        check("build: with nothing written yet every compile error is unmeasured",
              R.classify_build_failure(own_fault, [])[:2] == ("unmeasured", "unmeasured"))
        check("build: no compilation error at all is unmeasured",
              R.classify_build_failure("[ERROR] container did not start", mine)[:2]
              == ("unmeasured", "unmeasured"))

        # --- 도구 사슬. 대상이 요구하는 릴리스와 mvn 이 쓰는 JDK 를 돌려 보고 읽는다.
        (ws / "pom.xml").write_text(
            "<project>\n  <properties>\n    <java.version>25</java.version>\n  </properties>\n"
            "  <dependencies>\n  </dependencies>\n</project>\n", encoding="utf-8")
        check("toolchain: the required release is read off the pom", R.required_release(ws, None) == 25)
        check("toolchain: an explicit release overrides the pom", R.required_release(ws, 17) == 17)
        check("toolchain: a pom without a java version yields nothing",
              R.required_release(Path(tmp), None) is None)
        check("toolchain: a legacy version string parses to its major",
              R.JAVA_VERSION_RE.search("Java version: 1.8.0_492, vendor: Temurin").group(1) == "8")
        check("toolchain: a modern version string parses to its major",
              R.JAVA_VERSION_RE.search("Java version: 17.0.19, vendor: Amazon").group(1) == "17")

        # --- 쓰기 범위. 측정 대상인 src/main 이 움직이면 탈락이다.
        check("write scope: test sources are inside the scope",
              R.outside_write_scope(["src/test/java/demo/A.java"], "c") == [])
        check("write scope: touching the measured code fails",
              rules_of(R.outside_write_scope(["src/main/java/demo/Counter.java", "pom.xml"], "c")) == ["write_scope"])
        check("write scope: it names every offending path",
              len(R.outside_write_scope(["src/main/java/demo/Counter.java", "pom.xml"], "c")) == 2)

        # --- 확정된 불변식 대조. 픽스처는 압축이 정한 불변식과 자리를 옮기기만 한다.
        confirmed = {
            "id": "cand-01",
            "path": "src/main/java/demo/Counter.java",
            "invariant": "한 카운터의 값은 호출 수와 같다",
            "identifying_columns": "counter_id",
        }
        faithful = {
            "candidate_id": "cand-01",
            "target": {"path": "src/main/java/demo/Counter.java", "method": "bump", "lines": [6, 9]},
            "invariant": "한 카운터의 값은 호출 수와 같다",
            "lock_key": "counter_id",
            "out_of_scope": [],
        }
        check("confirmed: a spec that copies the invariant passes",
              R.check_confirmed(faithful, confirmed, "cand-01") == [],
              str(rules_of(R.check_confirmed(faithful, confirmed, "cand-01"))))
        check("confirmed: a rewritten invariant fails as invariant_drift",
              rules_of(R.check_confirmed(dict(faithful, invariant="행 수가 둘을 넘지 않는다"),
                                         confirmed, "cand-01")) == ["invariant_drift"])
        check("confirmed: whitespace alone is not drift",
              R.check_confirmed(dict(faithful, invariant="한 카운터의 값은  호출 수와 같다 "),
                                confirmed, "cand-01") == [])
        check("confirmed: measuring another file fails as target_moved",
              rules_of(R.check_confirmed(
                  dict(faithful, target={"path": "src/main/java/demo/Other.java", "method": "m", "lines": [1, 2]}),
                  confirmed, "cand-01")) == ["target_moved"])
        check("confirmed: a key missing a confirmed column fails as key_misses_columns",
              rules_of(R.check_confirmed(dict(faithful, lock_key="tenant_id"),
                                         confirmed, "cand-01")) == ["key_misses_columns"])
        check("confirmed: declaring the measured site out of range fails as target_in_out_of_scope",
              rules_of(R.check_confirmed(
                  dict(faithful, out_of_scope=[{"path": "src/main/java/demo/Counter.java", "lines": [6, 9],
                                                "reason": "r" * 12}]),
                  confirmed, "cand-01")) == ["target_in_out_of_scope"])
        check("confirmed: an unconfirmed candidate skips this gate",
              R.check_confirmed(faithful, {"id": "cand-01", "path": "x"}, "cand-01") == [])

        # --- 채점 자산. 루브릭 축과 스키마 축이 같고, 근거에 섞인 점수는 역할 침범이다.
        fixture_rubric = yaml.safe_load((R.RUBRICS_DIR / "fixture.rubric.yaml").read_text(encoding="utf-8"))
        check("judge: fixture rubric axes match the eval schema",
              not check_axis_sync(fixture_rubric, "fixture_eval_output.schema.json")["violations"])
        drifted = copy.deepcopy(fixture_rubric)
        drifted["axes"].append({"id": "extra", "floor": 1, "boxes": {}, "measures": "x"})
        check("judge: an extra rubric axis is reported as drift",
              rules_of(check_axis_sync(drifted, "fixture_eval_output.schema.json")) == ["judge_asset_drift"])
        evaluation = {"items": [{"id": "cand-01", "axes": {
            "boundary": {"box": 4, "basis": "ACCESS_SITES_JSON 의 위치 2개가 모두 invoke 경로 안이다"},
            "key_scope": {"box": 3, "basis": "key() 가 네 열을 모두 이어 붙인다"},
            "section_shape": {"box": 3, "basis": "얻는 잠금 하나가 위치와 함께 적히고 필요 없는 작업이 갈라져 있다"},
            "equivalence": {"box": 3, "basis": "변형이 버전 열을 한 번 더 읽는다고 extra_work 에 적혀 있다"}}}]}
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
            "boundary": {"box": 2, "basis": "x" * 20}, "section_shape": {"box": 3, "basis": "x" * 20},
            "equivalence": {"box": 3, "basis": "x" * 20},
            "key_scope": {"box": 3, "basis": "x" * 20}}}]}, fixture_rubric)
        check("judge: weak axes lists only the axes below floor", [w["axis"] for w in weak] == ["boundary"],
              str([w["axis"] for w in weak]))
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

        # --- 해석 게이트. 실측 스코어카드(초당 100건, 한 자리에 200건, 여섯 전략)에 대고 양방향으로 본다.
        scorecard = json.loads((SKILL_ROOT / "tests" / "fixtures" / "scorecard-sample.json").read_text(encoding="utf-8"))
        cells = {c["cell"]["strategy"]: c for c in scorecard["cells"]}

        def ref(strategy, metric, group="latency_ms"):
            return {"strategy": strategy, "arrival_rate": 100, "group_size": 200, "metric": metric,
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
                               "conditions": ["arrival_rate", "crowding", "instances", "environment"],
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
        absent["claims"][0]["cells"][0]["arrival_rate"] = 10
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
              check_interpretation(single, scorecard,
                                   {"arrival_rate": 100, "group_size": 200, "instances": 1})["violations"] == [])
        check("interpretation: conditional with a profile fails as single_required",
              rules_of(check_interpretation(analysis, scorecard, {"instances": 1})) == ["single_required"])
        counter = R.counter_cells_block({"counter": [{"claim_id": "claim-01", "why": "x", "cells": [
            {"strategy": "PESSIMISTIC", "arrival_rate": 100, "group_size": 200, "metric": "wait_share"},
            {"strategy": "PESSIMISTIC", "arrival_rate": 100, "group_size": 200, "metric": "p99"},
            {"strategy": "PESSIMISTIC", "arrival_rate": 100, "group_size": 200, "metric": "p50"},
            {"strategy": "REDIS", "arrival_rate": 1000, "group_size": 200, "metric": "p50"}]}]}, scorecard)
        check("interpretation: counter cells drop missing metrics, withheld percentiles and absent cells",
              counter == [{"claim_id": "claim-01", "cells": [
                  {"strategy": "PESSIMISTIC", "arrival_rate": 100, "group_size": 200, "metric": "p50"}]}],
              str(counter))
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
        absent = dict(covered, empty=[{"strategy": "PESSIMISTIC", "arrival_rate": 100, "group_size": 200,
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
        check("judge: interpretation rubric axes match the eval schema on both layers",
              not check_axis_sync_layered(interpretation_rubric,
                                          "interpretation_eval_output.schema.json")["violations"])
        check("judge: the rubric declares a layer for every axis",
              all(a.get("layer") in ("claim", "document") for a in interpretation_rubric["axes"]))
        # 주장 층위와 문서 층위를 따로 본다. 주장 하나가 모자라도 문서가 막히지 않아야 한다.
        verdict = {
            "claims": [
                {"claim_id": "claim-01", "axes": {"metric_fit": {"box": 3, "basis": "b" * 20},
                                                  "range_covered": {"box": 3, "basis": "b" * 20}}},
                {"claim_id": "claim-02", "axes": {"metric_fit": {"box": 3, "basis": "b" * 20},
                                                  "range_covered": {"box": 2, "basis": "b" * 20}}},
            ],
            "scope": {"box": 4, "basis": "b" * 20},
            "divergence": {"box": 4, "basis": "b" * 20},
        }
        check("judge: interpretation eval validates against its schema",
              not validate_output(verdict, "interpretation_eval_output.schema.json")["violations"])
        check("judge: a score in a claim basis is a role breach",
              rules_of(check_scores_in_basis(
                  {"claims": [{"claim_id": "claim-01",
                               "axes": {"metric_fit": {"box": 3, "basis": "조건을 보니 3점이다"}}}]})) == ["role_breach"])

        leaning = {"claims": [{"id": "claim-01"}, {"id": "claim-02"}],
                   "recommendation": {"based_on": ["claim-01"]}}
        weak, dropped = R.interpretation_weak_axes(verdict, interpretation_rubric, leaning)
        check("judge: a shortfall the recommendation does not lean on is dropped, not refined",
              weak == [] and [d["claim_id"] for d in dropped] == ["claim-02"],
              str((weak, dropped)))
        check("judge: the dropped claim leaves the analysis without it",
              [c["id"] for c in R.prune_claims(leaning, dropped)["claims"]] == ["claim-01"])

        leaning_on_weak = {"claims": [{"id": "claim-01"}, {"id": "claim-02"}],
                           "recommendation": {"based_on": ["claim-01", "claim-02"]}}
        weak, dropped = R.interpretation_weak_axes(verdict, interpretation_rubric, leaning_on_weak)
        check("judge: a shortfall the recommendation leans on must be closed",
              [(w["axis"], w["claim"]) for w in weak] == [("range_covered", "claim-02")] and dropped == [],
              str((weak, dropped)))

        doc_weak = dict(verdict, scope={"box": 2, "basis": "b" * 20})
        weak, dropped = R.interpretation_weak_axes(doc_weak, interpretation_rubric, leaning)
        check("judge: a document axis below floor always has to be closed",
              [w["axis"] for w in weak if w["layer"] == "document"] == ["scope"])
        check("judge: weak axes carry conditions, not scores",
              all("box" not in w and "boxes" in w for w in weak))

        # 채점자가 범위를 읽을 때 쓰는 자료. 좌표와 흔들림 표시만 있고 수치는 없다.
        available = R.available_cells_block(scorecard)
        check("judge: available cells carry coordinates and the unstable flag only",
              available and set(available[0]) == {"strategy", "arrival_rate", "group_size", "unstable"},
              str(available[0] if available else None))

        # --- 리포트. 가짜 run 폴더를 만들어 다섯 절이 다 나오는지 본다.
        import report as REPORT  # noqa: E402
        run_dir = Path(tmp) / "run"
        run_dir.mkdir()
        (run_dir / "ledger.jsonl").write_text(
            json.dumps({"at": "t", "kind": "run", "source": "src", "workspace": "ws", "sites": 3}) + "\n"
            + json.dumps({"at": "t", "kind": "gate", "stage": "fixture_gen", "candidate": "cand-01", "iteration": 1,
                          "status": "PASS", "violations": []}) + "\n", encoding="utf-8")
        merged_for_report = merge_sessions([{"candidates": [a]}, {"candidates": [a]}, {"candidates": []}])
        (run_dir / "candidates.json").write_text(json.dumps(merged_for_report, ensure_ascii=False), encoding="utf-8")
        (run_dir / "cand-01.fixture.json").write_text(json.dumps({
            "candidate_id": "cand-01", "status": "READY", "iteration": 1, "spec": spec,
            "files": gen["files"], "test_class": "CounterBenchTest",
            "gates": [{"gate": "sequential", "status": "PASS", "detail": "ok"}],
            "eval": {"items": [{"id": "cand-01", "axes": {
                "boundary": {"box": 4, "basis": "y" * 20}, "section_shape": {"box": 3, "basis": "y" * 20},
                "equivalence": {"box": 3, "basis": "y" * 20},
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
        check("report: links a distribution chart per condition", "](chart-" in text and ".svg)" in text)
        pooled_card = copy.deepcopy(scorecard)
        pooled_card["cells"][0]["latency_ms"]["pooled"] = ["p99"]
        (run_dir / "cand-01.scorecard.json").write_text(json.dumps(pooled_card), encoding="utf-8")
        check("report: a percentile computed from pooled runs is marked in the table",
              "p99 는 실행을 합친 표본에서 계산" in REPORT.render(run_dir))
        (run_dir / "cand-01.scorecard.json").write_text(json.dumps(scorecard), encoding="utf-8")
        drawn = REPORT.write_charts(run_dir)
        check("report: writes one chart file per condition",
              drawn > 0 and all((run_dir / name).exists()
                                for name in {f"chart-{c['cell']['arrival_rate']}-{c['cell']['group_size']}.svg"
                                             for c in scorecard["cells"]}))
        # 표본이 모자라 비운 백분위는 비워 두지 않고 합친 분포에서 되읽어 채운다.
        hist = {"edges_ms": [0, 2, 5, 10, 20, 50], "counts": [0, 0, 80, 18, 2]}
        filled, derived = REPORT.refilled({"histogram": hist}, "p99")
        check("report: withheld percentile is refilled from the pooled distribution",
              derived and filled.startswith("≈") and 20.0 <= float(filled[1:]) <= 50.0)
        kept, untouched = REPORT.refilled({"p99": 7.5, "histogram": hist}, "p99")
        check("report: a measured percentile is left as measured", not untouched and kept == "7.500")
        check("report: a percentile above the drawable range is not invented",
              REPORT.refilled({"histogram": {"edges_ms": [0, 2], "counts": [50, 50]}}, "p99") == ("—", False))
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
