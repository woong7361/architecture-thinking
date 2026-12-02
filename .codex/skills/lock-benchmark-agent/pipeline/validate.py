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


def check_scores_in_basis(eval_output: dict) -> dict:
    """채점 근거 문장에 점수 표기가 섞였는지 본다. 역할 침범으로 따로 적는다."""
    violations = []
    for item in eval_output.get("items", []):
        for axis, box in (item.get("axes") or {}).items():
            basis = str(box.get("basis", ""))
            if SCORE_IN_PROSE.search(basis):
                violations.append({
                    "rule": "role_breach", "point": item.get("id", "?"), "where": f"axes/{axis}/basis",
                    "detail": "근거 문장에 점수 표기가 섞였다", "verdict": "violation",
                })
    return {"violations": violations}


def check_axis_sync(rubric: dict, schema_name: str) -> dict:
    """루브릭의 축 집합과 채점 스키마의 축 집합이 같은지 본다. 갈라지면 어느 축 하나가 영원히 채점되지 않는다."""
    schema = load_schema(schema_name)
    axes_schema = schema["properties"]["items"]["items"]["properties"]["axes"]
    declared = sorted(a["id"] for a in rubric["axes"])
    required = sorted(axes_schema.get("required", []))
    if declared == required:
        return {"violations": []}
    return {"violations": [{
        "rule": "judge_asset_drift", "point": schema_name, "where": "axes",
        "detail": f"루브릭은 {declared}, 스키마는 {required}", "verdict": "violation",
    }]}
