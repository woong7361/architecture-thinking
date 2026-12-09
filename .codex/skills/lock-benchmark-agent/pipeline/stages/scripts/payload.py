"""단계별 payload 구성.

차단은 runner 가 payload 를 구성해 물리적으로 막고, 프롬프트가 "받은 것만 보고 판단하라"를 함께 적는다.
프롬프트만으로 막지 않는다. 입력에 있는 정보를 무시하라는 지시는 그 정보를 한 번 더 읽게 만든다.

`source-evidence-agent/pipeline/stages/scripts/payload.py` 의 `block`·`compose`·`read_prompt`·`check_blocking`
모양을 가져왔다. 허용 표는 이 하네스의 설계(plan.md 「판정 설계」)를 옮긴 것이다.
"""

from __future__ import annotations

import json
from pathlib import Path


TERMS_FILE = "_terms.md"


def read_prompt(path: Path) -> str:
    """단계 프롬프트 앞에 공용 용어를 붙여 돌려준다.

    단계를 맡는 세션은 앞뒤 단계를 보지 못하므로, 프롬프트에 쓰인 말의 뜻을 그 프롬프트 안에서 알 수 있어야 한다.
    용어를 단계마다 따로 적으면 같은 말이 단계별로 갈라지므로 한 파일에 두고 모든 단계에 붙인다.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"stage prompt not found: {path}\n프롬프트는 pipeline/prompts/ 에 있다. 붙기 전에는 이 단계를 돌릴 수 없다."
        )
    terms = path.parent / TERMS_FILE
    if not terms.exists():
        raise FileNotFoundError(
            f"shared terms not found: {terms}\n모든 단계 프롬프트 앞에 붙는 용어 파일이다. 없으면 단계를 돌리지 않는다."
        )
    return terms.read_text(encoding="utf-8").rstrip() + "\n\n---\n\n" + path.read_text(encoding="utf-8")


def block(label: str, value: object) -> str:
    """payload 한 덩이를 라벨 붙은 JSON 블록으로 만든다."""
    return f"{label}:\n{json.dumps(value, ensure_ascii=False, indent=2)}\n"


def compose(*blocks: str) -> str:
    return "\n".join(part for part in blocks if part)


# 단계마다 봐도 되는 입력. 표에 없는 것은 전달하지 않는다.
#
#   채점은 반론의 문장을 받지 않는다. 반론이 찾은 좌표는 runner 가 추출기 결과와 합쳐 ACCESS_SITES_JSON /
#   COUNTER_CELLS_JSON 으로만 넘긴다. 정제는 점수 원문 대신 미달 축의 이름과 칸 조건(WEAK_AXES_JSON)만 받는다.
ALLOWED = {
    "discover": ("WORKSPACE_JSON", "SITES_JSON"),
    # 압축은 불변식을 확정하려면 코드를 읽어야 하므로 워크스페이스를 받는다. 뒤 단계의 산출은 받지 않는다.
    "compress": ("CANDIDATES_JSON", "WORKSPACE_JSON"),
    # 채점은 압축이 적은 폐기 이유까지 받는다. 폐기는 게이트가 가리고, 축은 살아남은 묶음만 본다.
    "compress_eval": ("COMPRESSION_JSON", "WORKSPACE_JSON", "RUBRIC_JSON"),
    # EXPECTED_STRATEGIES_JSON 은 추출기가 대상에 있다고 본 전략이다. 게이트가 그 전략의 변형을 요구하므로
    # 생성기도 무엇을 제공해야 하는지 알아야 한다. 알려주지 않으면 게이트에서만 떨어지고 왜 떨어졌는지 모른다.
    "fixture_gen": ("CANDIDATE_JSON", "WORKSPACE_JSON", "GRID_JSON", "FIXTURE_CONTRACT_JSON",
                    "EXPECTED_STRATEGIES_JSON"),
    # ACCESS_SITES_JSON 은 boundary 축의 분모다. 좌표만 있고 판단이 없으므로 정제에 넘겨도 된다. 넘기지 않으면
    # 정제는 어느 좌표를 설명해야 하는지 모른 채 부르는 쪽 메서드만 적어 세 번 다 같은 축에서 떨어진다.
    "fixture_refine": ("CANDIDATE_JSON", "WORKSPACE_JSON", "GRID_JSON", "FIXTURE_CONTRACT_JSON",
                       "SPEC_JSON", "FILES_JSON", "VIOLATIONS_JSON", "WEAK_AXES_JSON", "ACCESS_SITES_JSON",
                       "EXPECTED_STRATEGIES_JSON"),
    "fixture_critique": ("SPEC_JSON", "FILES_JSON", "WORKSPACE_JSON"),
    "fixture_eval": ("SPEC_JSON", "FILES_JSON", "WORKSPACE_JSON", "ACCESS_SITES_JSON", "RUBRIC_JSON"),
    "analyze": ("SCORECARD_JSON", "SPEC_JSON", "PROFILE_JSON"),
    "critique": ("SCORECARD_JSON", "CLAIMS_JSON"),
    # AVAILABLE_CELLS_JSON 은 그 전략의 조건이 전부 어디인가다. 좌표만 있고 판단이 없다. 넘기지 않으면
    # 채점자가 "범위 안을 다 보았는가"를 짐작으로 판정하게 된다.
    "eval": ("SCORECARD_JSON", "CLAIMS_JSON", "COUNTER_CELLS_JSON", "AVAILABLE_CELLS_JSON", "RUBRIC_JSON"),
    "refine": ("SCORECARD_JSON", "SPEC_JSON", "PROFILE_JSON", "CLAIMS_JSON", "VIOLATIONS_JSON",
               "WEAK_AXES_JSON"),
}


def check_blocking(stage: str, keys: list[str]) -> list[str]:
    """허용 표 밖의 키를 돌려준다. 비어 있어야 정상이다."""
    allowed = ALLOWED[stage]
    return sorted(key for key in keys if key not in allowed)
