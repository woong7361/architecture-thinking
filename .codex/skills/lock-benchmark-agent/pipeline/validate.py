"""산출 스키마 검증.

금지 산출물은 프롬프트에만 적지 않고 스키마에 박는다. 선언하지 않은 필드가 들어온 것은 역할 침범 후보이므로
다른 구조 오류와 분류를 가른다. 섞어 적으면 집계되지 않는다.

`source-evidence-agent/pipeline/validate.py` 의 `validate_output` 을 가져왔다. 그쪽의 주장 종류 검사는
이 하네스에 대상이 없어 옮기지 않았다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.validators import RefResolver

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"

ROLE_BREACH_VALIDATORS = {"additionalProperties", "unevaluatedProperties"}

# 채점 근거 문장 안에 점수가 숫자로 섞여 들어오는 것은 확장 금지로 잡히지 않는다. 그래서 따로 본다.
SCORE_IN_PROSE = re.compile(r"(\d\s*점|\b\d\s*/\s*[45]\b)")


def load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


# 스키마끼리 `다른파일.schema.json#/$defs/...` 로 참조한다. 빈 base_uri 로는 그 참조가 `/파일` 로 풀려
# 해석되지 않으므로, 가짜 URI 아래에 파일 이름으로 등록하고 같은 URI 를 base 로 준다. 상대 참조는
# urljoin 이 아는 스킴에서만 풀리므로 http 형태를 쓴다. 실제로 어디에도 접속하지 않는다.
SCHEMA_BASE = "http://lock-benchmark-agent.local/schemas/"


def _validator(name: str) -> Draft202012Validator:
    schema = load_schema(name)
    store = {}
    for path in SCHEMA_DIR.glob("*.schema.json"):
        store[SCHEMA_BASE + path.name] = json.loads(path.read_text(encoding="utf-8"))
    resolver = RefResolver(base_uri=SCHEMA_BASE + name, referrer=schema, store=store)
    return Draft202012Validator(schema, resolver=resolver)


def inline_refs(schema_name: str) -> dict:
    """다른 파일을 가리키는 `$ref` 를 그 정의로 바꿔 넣은 스키마를 돌려준다.

    모델에게는 스키마 파일 하나의 본문만 보여 줄 수 있다. 참조가 다른 파일에 있으면 모델은 그 필드를 모른 채
    쓰고, 실제로 첫 run 의 픽스처 명세가 전부 스키마에서 걸렸다. 검증은 참조를 그대로 두고 원본으로 하고,
    모델에 주는 사본만 푼다. 같은 파일 안의 `#/$defs/...` 는 모델도 따라갈 수 있으므로 두되, 끌어온 정의의
    내부 참조는 그 파일의 `$defs` 를 함께 가져와야 하므로 통째로 푼다.
    """
    import copy

    cache: dict[str, dict] = {}

    def load(name: str) -> dict:
        if name not in cache:
            cache[name] = load_schema(name)
        return cache[name]

    def pointer(doc: dict, frag: str):
        node = doc
        for part in frag.lstrip("#/").split("/"):
            if part:
                node = node[part]
        return node

    def walk(node, current_file: str, external: bool):
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                file_part, _, frag = ref.partition("#")
                if file_part:
                    target = copy.deepcopy(pointer(load(file_part), frag) if frag else load(file_part))
                    target.pop("$schema", None)
                    return walk(target, file_part, True)
                if external:
                    target = copy.deepcopy(pointer(load(current_file), frag))
                    return walk(target, current_file, True)
                return node
            return {key: walk(value, current_file, external) for key, value in node.items()}
        if isinstance(node, list):
            return [walk(item, current_file, external) for item in node]
        return node

    return walk(copy.deepcopy(load(schema_name)), schema_name, False)


def validate_output(instance: dict, schema_name: str) -> dict:
    """산출물 하나를 검증한다. 반환은 게이트와 같은 모양이다."""
    validator = _validator(schema_name)
    violations = []
    for error in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(part) for part in error.absolute_path) or "(root)"
        rule = "role_breach" if error.validator in ROLE_BREACH_VALIDATORS else "schema_violation"
        violations.append({
            "rule": rule,
            "point": schema_name,
            "where": where,
            "detail": error.message,
            "verdict": "violation",
        })
    return {"violations": violations}


def _walk_basis(node, path: str, found: list[tuple[str, str]]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "basis" and isinstance(value, str):
                found.append((path, value))
            else:
                _walk_basis(value, f"{path}/{key}" if path else str(key), found)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _walk_basis(value, f"{path}[{index}]", found)


def check_scores_in_basis(eval_output: dict) -> dict:
    """채점 근거 문장에 점수 표기가 섞였는지 본다. 어느 채점 스키마든 `basis` 라는 이름의 문장을 모두 본다."""
    found: list[tuple[str, str]] = []
    _walk_basis(eval_output, "", found)
    violations = []
    for where, basis in found:
        if SCORE_IN_PROSE.search(basis):
            violations.append({
                "rule": "role_breach", "point": "eval", "where": where,
                "detail": "근거 문장에 점수 표기가 섞였다", "verdict": "violation",
            })
    return {"violations": violations}


def _drift(schema_name: str, declared: list[str], required: list[str]) -> dict:
    if declared == required:
        return {"violations": []}
    return {"violations": [{
        "rule": "judge_asset_drift", "point": schema_name, "where": "axes",
        "detail": f"루브릭은 {declared}, 스키마는 {required}", "verdict": "violation",
    }]}


def check_axis_sync(rubric: dict, schema_name: str) -> dict:
    """항목마다 축 객체를 내는 채점 스키마(items[].axes)와 루브릭의 축 집합이 같은지 본다."""
    schema = load_schema(schema_name)
    axes_schema = schema["properties"]["items"]["items"]["properties"]["axes"]
    declared = sorted(a["id"] for a in rubric["axes"])
    return _drift(schema_name, declared, sorted(axes_schema.get("required", [])))


def check_axis_sync_layered(rubric: dict, schema_name: str) -> dict:
    """축이 두 층위로 나뉜 채점 스키마와 루브릭의 축 집합이 같은지 본다.

    주장 층위는 `claims[].axes` 의 required 와, 문서 층위는 최상위 required 와 맞춘다.
    """
    schema = load_schema(schema_name)
    claim_axes = schema["properties"]["claims"]["items"]["properties"]["axes"]
    violations = _drift(schema_name, sorted(a["id"] for a in rubric["axes"] if a.get("layer") == "claim"),
                        sorted(claim_axes.get("required", [])))["violations"]
    top = sorted(k for k in schema.get("required", []) if k not in ("unreadable", "claims"))
    violations += _drift(schema_name, sorted(a["id"] for a in rubric["axes"] if a.get("layer") == "document"),
                         top)["violations"]
    return {"violations": violations}


def check_axis_sync_flat(rubric: dict, schema_name: str) -> dict:
    """축이 최상위 필드인 채점 스키마와 루브릭의 축 집합이 같은지 본다. `unreadable` 은 축이 아니다."""
    schema = load_schema(schema_name)
    declared = sorted(a["id"] for a in rubric["axes"])
    required = sorted(k for k in schema.get("required", []) if k != "unreadable")
    return _drift(schema_name, declared, required)
