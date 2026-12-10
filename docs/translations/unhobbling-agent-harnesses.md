# 에이전트 하네스의 족쇄를 풀기

> 원문: [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/) · claude.dev Blog · Playbooks
> 저자: Lance Martin · 게재일: 2026-12-08 · 읽는 시간: 8분
> 번역: 2026-12-10. 원문 사이트가 제공하는 마크다운 원본을 바탕으로 전문을 옮겼다. 그림과 애니메이션은 `unhobbling-agent-harnesses/` 폴더에 함께 저장했다.

## 요약

이 글은 **하네스에 구조를 더하는 일과 Claude의 길을 비켜 주는 일 사이의 균형**을 다룬다. 하네스 엔지니어링은 흔히 모델의 한계를 메우거나 관찰된 실패를 고치기 위해 구조를 더하는 쪽으로 흘러간다. 그러나 모델이 더 유능해지면 예전에 유용했던 구조가 오히려 모델을 묶는 족쇄가 된다. 이 글은 그런 안티패턴을 세 묶음으로 나누어 설명하고, 장난감 수준의 고객지원 데스크 벤치마크에서 각 안티패턴이 비용과 정확도에 미친 영향을 수치로 보인다.

**세 묶음의 안티패턴**

1. **이미 사라진 결함을 메우는 패치.** "다시 확인하라"는 검증 의례는 비용을 약 23% 올리고 성능은 올리지 못했다. 모든 도구 호출을 검토하는 리뷰어 모델은 비용을 약 89% 올렸다. 생각을 소리 내어 적게 하는 추론 스캐폴드는 내장 사고 기능이 생긴 뒤로 불필요해졌고, Opus 5.5에서는 요청이 거절되는 원인이 될 수도 있다.
2. **문제를 어떻게 풀지 지시하기.** 고정된 절차, 좁은 도구, 잘못 조정된 서브에이전트가 여기 속한다. Claude Code는 시스템 프롬프트의 80% 이상을 제거해도 코딩 평가에서 손실이 없었다. 페르마의 마지막 정리 형식화에서는 전용 조율 플랫폼을 git과 SQL 데이터베이스 같은 범용 도구로 바꾸자 팀이 더 빨리 끝내고 출력 토큰은 1/3만 썼다. 전문가 서브에이전트에게 위임을 강제하면 비용이 약 55% 올랐다.
3. **자원 신호를 숨기거나 왜곡하기.** 너무 작은 토큰 예산은 Claude를 일찍 멈추게 만들어 교대 후반 티켓 해결률을 100%에서 41%로 떨어뜨렸다. 경과 시간을 보여 주지 않으면 Claude는 남은 시간을 잘못 판단한다. IMPORTANT, MUST 같은 부스터는 보정되지 않은 노력 신호라서 비용만 약 11% 올렸다.

**권고의 핵심**은 다음과 같다. 검증은 완료된 결과물에 대해 명확한 완료 기준으로 한 번 하고, 노력의 양은 effort 매개변수로 조절한다. 절차 대신 목표와 그 이유와 완료 기준을 주고, 쉘이나 SQL 같은 단순한 인터페이스의 범용 도구를 준다. 위임은 강제하지 않고 언제 가치가 있는지만 알려 준다. 실제 시간 제한과 토큰 제한을 그대로 보여 주고, 너무 작은 제한은 피하되 안전장치로서의 상한은 남긴다.

**실천 도구**로 `claude-api` skill의 `prompt-audit`와 `harness-audit` 명령을 소개한다. 여덟 가지 안티패턴을 심은 벤치마크에서 이 감사 명령은 티켓당 비용을 약 23% 낮추고 정확도를 약 0.8포인트 올렸다. 저자는 이 결과가 직접 심은 패턴에서 나온 것이므로 예시로만 받아들이라고 덧붙인다. 하네스 구조의 적정 구간은 모델이 발전할수록 계속 이동하므로, 감사 명령을 주기적으로 돌려 프롬프트와 하네스를 모델의 능력에 맞게 재조정하라는 것이 글의 결론이다.

---

## 본문

에이전트 하네스는 **구조를 더하는 일**과 **Claude의 길을 비켜 주는 일** 사이에서 균형을 잡아야 한다.

하네스 엔지니어링은 모델의 한계를 메우거나 관찰된 에이전트 실패를 고치기 위해, 규범적인 지시문처럼 **구조를 더하는** 작업을 수반하는 경우가 많다. 그러나 Claude가 더 유능해질수록, 더는 도움이 되지 않는 구조를 제거하여 **Claude의 길을 비켜 주는** 일이 중요해진다(그림 1).

이 글은 프런티어 모델을 묶어 두는 몇 가지 하네스 안티패턴을 짚는다. 또한 그것들을 찾아 고치도록 돕는 두 명령, `harness-audit`와 `prompt-audit`를 [claude-api skill](https://github.com/anthropics/skills/tree/main/skills/claude-api)에 담아 공개한다.

![성능을 하네스 구조에 대해 그린 개념 그래프. 새 모델의 곡선은 이전 모델보다 더 높이, 그리고 더 적은 구조에서 정점을 찍는다. 그래서 이전 모델에 꼭 맞던 하네스가 새 모델에는 과도한 제약이 된다.](unhobbling-agent-harnesses/fig-01.png)

**그림 1** 하네스 구조의 "골디락스" 구간은 모델마다 달라진다. 애니메이션: [fig-01.mp4](unhobbling-agent-harnesses/fig-01.mp4)

## Claude에게 더는 없는 결함을 메우기

Claude는 자기 작업을 점검하는 능력과 장기 과제를 수행하는 능력이 좋아졌고, 그 결과 어제의 모범 사례가 오늘의 안티패턴이 되었다. 아래의 패치들은 이제 성능 향상 없이 비용만 더하는 경우가 많다.

### 검증 의례

이전 Claude 모델은 [작업을 확인하지 않고 완료했다고 선언하곤 했다](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents). 이를 해결하기 위해 하네스는 "작업을 다시 확인하라"와 같은 규범적 지시문의 형태로 구조를 더했다.

Opus 5 출시부터 더 발전한 모델은 요청받지 않아도 자기 작업을 점검하기 시작했다. 이제 우리 문서는 [이런 종류의 검증 의례 지시문을 제거하라](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5#task-scope-and-over-verification)고 권고한다.

부정적 효과를 보여 주기 위해, 우리는 장난감 수준의 고객지원 데스크 벤치마크에 검증 의례를 넣어 보았다. Claude Opus 5.5에게 환불이나 에스컬레이션 뒤에는 주문을 다시 조회하라는 의례를 주입하자, 불필요한 조회 때문에 비용이 약 23% 늘었고 성능은 전혀 오르지 않았다(그림 2).

![프롬프트의 "다시 확인하라" 한 줄이 주문 조회를 한 번 더 추가하는 에이전트 루프. 막대그래프는 티켓당 비용이 의례 없이 1.59센트에서 의례를 넣자 1.95센트로 23% 오른 것을 보여 준다.](unhobbling-agent-harnesses/fig-02.png)

**그림 2** 고객지원 데스크 벤치마크에서, 환불이나 에스컬레이션 뒤에 주문을 다시 조회하라는 검증 의례는 44개 티켓 전체 평균으로 티켓당 비용을 약 23% 올렸다.

### 중복된 검토 단계

이전 Claude 모델은 장기 과제에서 신뢰성이 낮았다. 이는 Claude에게 **중간** 행동이나 작업 단계를 검토하게 하여 다음 결정을 이끄는 식으로 구조를 더한 하네스로 완화할 수 있었다. 예를 들어 Claude Opus 4.5로 게임 메이커를 만들 때, 우리는 [평가자 에이전트를 추가해](https://www.anthropic.com/engineering/harness-design-long-running-apps) 각 빌드 단계 뒤에 앱을 테스트하게 했다.

Claude Opus 4.6에서는 이 평가자를 중간 빌드 단계에서 빼내어 최종 애플리케이션에 대한 단 한 번의 작업 완료 점검으로 옮겼다. 이제는 Claude Code의 [`/goal`](https://code.claude.com/docs/en/goal)이나 Claude Managed Agents(베타)의 [동적 워크플로](https://platform.claude.com/docs/en/managed-agents/workflow-runs) 같은 하네스 기능으로 그런 최종 완료 점검을 할 수 있다.

고객지원 데스크 벤치마크에서, 모든 도구 호출을 점검하는 리뷰어는 티켓당 비용을 약 89% 올렸고 정확도는 개선하지 못했다(그림 3).

![리뷰어 모델이 모든 도구 호출을 도구에 도달하기 전에 점검하는 에이전트 루프. 막대그래프는 티켓당 비용이 리뷰어 없이 1.81센트에서 리뷰어를 두자 3.42센트로 89% 오른 것을 보여 준다.](unhobbling-agent-harnesses/fig-03.png)

**그림 3** 고객지원 데스크 벤치마크에서, 모든 도구 호출을 점검하는 리뷰어 모델은 기준 하네스 대비 티켓당 비용을 평균 약 89% 올렸다.

### 추론 스캐폴드

내장 사고 기능이 생기기 전, Claude는 눈에 보이는 출력 안에서만 추론할 수 있었다. 하네스는 Claude에게 생각을 소리 내어 말하게 하거나 특정 `<brainstorm>` 태그 안에서 브레인스토밍하게 하는 구조를 더했다. 뒤에는 하네스가 도구 호출 사이에 사고를 가능하게 하는 전용 ["think" 도구](https://www.anthropic.com/engineering/claude-think-tool)를 쓰기도 했다.

Claude 4 모델부터 [교차 사고](https://platform.claude.com/docs/en/build-with-claude/extended-thinking)로 Claude가 도구 호출 사이에서 기본적으로 추론할 수 있게 되었고, 전용 think 도구는 대부분의 경우 불필요해졌다. [Opus 5.5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5)에서는 Claude에게 추론 과정을 써 내라고 요구하는 지시문이 요청이 거절되는 원인이 될 수도 있다.

## Claude에게 문제를 어떻게 풀지 지시하기

구조는 Claude가 문제를 푸는 방법을 규정할 수 있지만, 이제 Claude는 스스로 더 나은 해법을 찾아내는 경우가 많다(그림 4).

![도구 호출에 "고정된 단계" 상자가 붙은 에이전트 루프. 그 옆에서 다섯 단계짜리 긴 경로와 Claude의 더 짧은 두 단계 경로가 모두 시작에서 완료로 이어진다.](unhobbling-agent-harnesses/fig-04.png)

**그림 4** 하네스는 문제를 푸는 특정한 방식을 지정하여 Claude를 제약할 수 있다. 애니메이션: [fig-04.mp4](unhobbling-agent-harnesses/fig-04.mp4)

### 고정된 절차 안내

이전 Claude 모델은 과제를 어떻게 수행할지에 대한 안내가 필요한 경우가 많았다. 하네스는 이 구조를 단계 순서가 고정된 [워크플로](https://www.anthropic.com/research/building-effective-agents)처럼 코드로 더하거나 규칙으로 더했다. 우리 게임 메이커에서 Claude Opus 4.5는 일관성을 유지하기 위해 [긴 빌드를 스프린트로 나누어야](https://www.anthropic.com/engineering/harness-design-long-running-apps) 했고, Claude Code는 파일 삭제 같은 실수를 막기 위해 규칙을 썼다.

Claude Opus 5와 Claude Fable 5 같은 모델에 대해 Claude Code는 많은 고정 규칙을 포함하여 [시스템 프롬프트의 80% 이상](https://claude.dev/blog/the-new-rules-of-context-engineering-for-claude-5-generation-models/)을 제거했는데, 코딩 평가에서 측정 가능한 손실은 없었다. 이 변화는 판단을 프롬프트에서 Claude로 옮겼다.

예를 들어 옛 Claude Code 시스템 프롬프트는 Claude에게 기본적으로 주석을 피하라고 했다. 그 규칙은 미리 정해진 것이어서 상세한 docstring이 있는 코드베이스에서는 틀릴 수 있었다. 이를 대체한 프롬프트는 주변 코드의 "주석 밀도, 네이밍, 관용구"에 맞추라고 했고, 그래서 Claude는 코드베이스의 맥락에 근거하여 판단하게 되었다.

[페르마의 마지막 정리](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/)(FLT) 형식화도 비슷한 전환을 보여 준다. [첫 형식화](https://www.anthropic.com/research/formalizing-fermats-last-theorem)에서는 초기 시도 여러 번에서 에이전트들이 프로젝트의 갈피를 잃었다. 우리는 에이전트가 작업을 나누고 추적하는 방식을 조직해 주는 플랫폼인 Prove2Me로 전환하여 구조를 더했다. 그 뒤 Claude Fable 5.1에 대략 비견되는 내부 연구 모델이 증명을 완성했다. [이후의 실행](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/)에서는 Prove2Me를 git과 SQL 데이터베이스 같은 범용 도구로 대체했다. Fable 5.2의 초기 버전이 팀을 어떻게 조율할지 스스로 선택했다(그림 5). 이전 증명의 일부에서 출발한 그 팀은 더 빨리 끝냈고 출력 토큰은 3분의 1만 썼다.

![30시간 실행의 애니메이션. 데이터베이스는 비어 있는 상태로 시작한다. 리드 에이전트가 announce, assign, notes, subtasks, landed라는 테이블을 만들고, 다른 테이블이 뒤따른다. 1,000개 에이전트로 이루어진 팀이 테이블에 쓰는 것은 팀에서 각 테이블로 내려가는 빨간 선으로, 테이블에서 읽는 것은 각 테이블에서 같은 팀으로 내려가는 녹색 선으로 표시된다. 30시간째에 쓰기는 36,612회, 읽기는 311,734회에 이른다. 가장 바쁜 테이블은 notes로, 쓰기 20,625회와 읽기 177,177회를 기록했다.](unhobbling-agent-harnesses/fig-05.png)

**그림 5** FLT 형식화에서 우리는 Claude에게 데이터베이스를 주었지만 어떻게 쓸지는 말하지 않았다. 리드 에이전트가 테이블을 만들었고, 1,000개 에이전트 팀이 거기에 썼으며(빨간색) 거기서 읽었다(녹색). 애니메이션: [fig-05.mp4](unhobbling-agent-harnesses/fig-05.mp4)

### 좁은 도구

도구는 Claude가 취할 수 있는 행동을 결정함으로써 Claude가 문제를 푸는 방식을 형성한다. 좁은 도구는 특정 행동을 쉽게 찾고 쓸 수 있게 하여 덜 유능한 모델을 도울 수 있다. 예를 들어 메시징 도구는 에이전트에게 명확한 소통 방법을 준다.

그러나 Claude가 더 유능해지면 좁은 도구는 천장이 될 수 있다. 그 도구가 무엇을 할 수 있는지를 작성자가 미리 정해 두기 때문이다. 더 유능한 모델은 범용 도구를 더 잘 활용할 수 있다. 범용 도구는 Claude가 잘 이해하는 단순한 인터페이스와 넓은 용도를 짝지어 놓은 경우가 많다.

[FLT](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/) 작업에서 우리는 에이전트에게 메시징 도구 대신 공유 SQL 데이터베이스를 주었다. Claude는 공지, 배정, 메모, 하위 과제, 완료된 작업을 위한 데이터베이스 테이블을 만들었다(그림 5).

### 잘못 조정된 서브에이전트

하네스는 작업을 나누는 방식으로도 Claude가 문제를 푸는 방법을 형성할 수 있다. 이전 모델에서는 하네스가 미리 정의된 서브에이전트 역할에 따라 컨텍스트를 나누고 서브에이전트 위임 결정을 강제하는 구조를 더하기도 했다.

Claude는 컨텍스트 관리가 좋아졌고 [지시받지 않아도 서브에이전트에 위임한다](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices#subagent-orchestration). 여러 기업 배포 사례에서 우리는 skill로 컨텍스트를 관리하는 단일 에이전트가 미리 정의된 전문가 서브에이전트 팀보다 자주 더 좋은 성과를 낸다는 것을 [발견했다](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop).

고객지원 데스크 벤치마크에서, 전문가 에이전트를 단지 쓸 수 있게 두는 대신 사실 확인을 반드시 전문가에게 보내도록 요구하자 티켓당 비용이 약 55% 올랐다. 전문가는 자기 나름의 조회를 수행했고, Claude도 어차피 같은 주문을 조회하는 경우가 많았다(그림 6).

![프롬프트의 "반드시 위임하라" 한 줄이 작업을 전문가 에이전트에게 보내고, 전문가가 자체 조회를 수행하는 동안 Claude 자신의 조회도 계속되는 에이전트 루프. 막대그래프는 티켓당 비용이 강제 없이 1.63센트에서 강제하자 2.52센트로 55% 오른 것을 보여 준다.](unhobbling-agent-harnesses/fig-06.png)

**그림 6** 고객지원 데스크 벤치마크에서, 사실 확인을 전문가에게 위임하도록 강제하자, 전문가를 제공하되 요구하지는 않은 같은 하네스에 비해 티켓당 평균 비용이 약 55% 올랐다.

## 자원 신호를 숨기거나 왜곡하기

문제를 어떻게 풀지 결정하기 위해, Claude는 시간이 얼마나 있는지, 얼마나 쓸 수 있는지, 얼마나 열심히 일해야 하는지 아는 것에서 자주 이득을 얻는다. 하네스는 이런 신호를 숨기거나 왜곡할 수 있다(그림 7).

![Claude에서 완료로 가는 세 경로. 숨겨진 제한은 작업을 끊어 버리고, 보이지만 너무 작은 제한은 Claude를 일찍 마무리하게 하며, 작업 크기에 맞춰진 보이는 제한은 끝까지 마치게 한다.](unhobbling-agent-harnesses/fig-07.png)

**그림 7** Claude는 보이지 않는 제한을 염두에 두고 계획할 수 없고, 너무 작은 제한은 작업을 일찍 멈춘다. 애니메이션: [fig-07.mp4](unhobbling-agent-harnesses/fig-07.mp4)

### 너무 작은 토큰 예산

하네스는 고정된 토큰 예산처럼 Claude의 작업 출력을 제한하는 구조를 더할 수 있다. 토큰 사용량은 모델마다 다르고, 한 모델에 맞춘 예산이 다른 모델에는 너무 작을 수 있다.

예를 들어 [요청당 출력 토큰](https://platform.claude.com/docs/en/models/opus-5-5/migration-guide)을 늘릴 수 있는 사고 기능은 Claude Opus 4.8과 그 이전 Opus 모델에서는 기본적으로 꺼져 있었다. Opus 5.5에서는 항상 켜져 있다.

예산이 과제에 비해 너무 작으면 Claude는 작업이 끝나기 전에 멈출 수 있다. 고객지원 데스크 벤치마크에서 우리는 12개 티켓으로 이루어진 한 교대에 6,000 토큰 예산을 주고 카운트다운을 보여 주었다.

제한을 강제하는 것은 아무것도 없었지만, 카운트다운이 바닥나자 Claude는 멈추고 아무도 받아 가지 않는 인계 메모를 썼다. 각 교대의 마지막 다섯 티켓 가운데 41%만 해결했는데, 40,000 토큰 예산에서는 100%였다(그림 8).

![6,000 토큰 카운트다운이 도구 결과와 함께 도착하고, Claude가 아무도 받아 가지 않는 인계 메모를 쓰는 에이전트 루프. 막대그래프는 교대 후반 티켓 해결률이 40,000 토큰 예산의 100%에서 6,000 토큰 예산의 41%로 59포인트 떨어진 것을 보여 준다.](unhobbling-agent-harnesses/fig-08.png)

**그림 8** 장난감 수준의 고객지원 데스크 벤치마크에서, 12개 티켓 교대에 6,000 토큰 예산을 주자 교대 후반 티켓 90개 가운데 37개(41%)만 해결되었고, 같은 카운트다운을 40,000 토큰으로 주자 90개 가운데 90개가 해결되었다. 교대 후반은 18개 교대에 걸친 각 교대의 마지막 다섯 티켓을 뜻한다.

### 시간 감각의 부재

하네스는 타임아웃처럼 Claude가 일할 수 있는 시간을 제한하는 구조를 더할 수 있다. 그 제한에 대비하여 경과 시간을 보여 주는 시계가 없으면, Claude는 얼마나 오래 일했는지 잘못 판단할 수 있다. 타임아웃 전에 끝낼 수 없는 작업을 시작하거나, 작업을 점검할 시간이 아직 있는데 멈출 수도 있다.

Opus 5.5는 하네스가 경과 시간을 보여 주면 [그에 매우 민감하게 반응한다](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-5#time-signals-for-multi-agent-harnesses). 이는 Claude가 할당된 시간을 어떻게 쓸지 결정해야 하는 서브에이전트 관리에 유용하다. 시간 예산이 있으면 Claude는 작업 속도를 조절하고 더 많은 서브에이전트를 병렬로 돌려 더 빨리 끝낼 수 있다.

### 부스터

이전 모델은 지시문에 덜 반응했다. 하네스는 IMPORTANT, MUST, CRITICAL 같은 지시문 부스터를 포함하여 Claude에게서 노력을 끌어내기 위한 구조를 더했다.

그 뒤로 Claude는 시스템 프롬프트에 [더 민감하게 반응하게](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices#tool-usage) 되었고, [effort 매개변수](https://platform.claude.com/docs/en/build-with-claude/effort)로 얼마나 많이 일할지 조절할 수 있다. 부스터는 이제 부차적이고 보정되지 않은 노력 신호다. 고객지원 데스크 벤치마크에서 "모든 티켓에 특히 신중하라"는 지시는 환불 티켓에서 고객의 환불 이력 확인을 추가했고, 비용을 약 11% 올렸다(그림 9).

![프롬프트의 "특히 신중하라" 한 줄이 환불 이력 확인을 추가하는 에이전트 루프. 막대그래프는 티켓당 비용이 부스터 없이 1.59센트에서 부스터를 넣자 1.77센트로 11% 오른 것을 보여 준다.](unhobbling-agent-harnesses/fig-09.png)

**그림 9** 고객지원 데스크 벤치마크에서, 모든 티켓에 특히 신중하라고 말하는 부스터는 티켓당 비용을 평균 11% 올렸다.

## 구조를 더하고 빼기

### 전반적인 지침

이 안티패턴들을 해결하고 피하는 방법에 대한 우리의 현재 지침은 다음과 같다.

**검증**

- 완료된 작업에 대해 명확한 완료 기준으로 [점검을 실행한다](https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/).
- 구체적인 검증 실패를 Claude에게 돌려보내고, 재시도 횟수를 제한한다.
- 중복된 검증 지시문이나 중간 품질 검토 단계를 피한다.

**노력**

- Claude가 얼마나 열심히 일할지는 [effort](https://platform.claude.com/docs/en/build-with-claude/effort)로 조절한다.
- 부스터(IMPORTANT, MUST, CRITICAL)와 대본처럼 짜인 추론을 피한다.
- 작업이 얕아 보이면 지시문을 더하기 전에 더 높은 effort를 시도한다.

**절차 안내**

- Claude에게 목표, [그 뒤에 있는 이유](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices#add-context-to-improve-performance), 완료 기준을 준다.
- 순서나 완전성이 중요한 경우가 아니라면 단계를 규정하지 않는다.
- 낡은 규칙을 제거한다.
- 남겨 두는 규칙에는 언제 적용되고 왜 그런지를 적는다.

**도구 설계**

- Claude에게 단순한 인터페이스의 범용 도구를 준다(예: 쉘이나 SQL).
- 서로 겹치는 단일 목적 도구를 피한다.
- 경계를 강제하는 좁은 도구나, 테스트로 유용함이 확인된 좁은 도구는 남긴다.

**멀티 에이전트**

- Claude에게 [서브에이전트 위임이 언제 가치 있는지](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5#controlling-subagent-spawning) 알려 준다.
- 의무적인 위임을 피한다.
- Claude가 [각 부분에 필요한 컨텍스트에 따라 작업을 나누게](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop) 한다.
- 고정된 서브에이전트 역할을 피한다(예: 조직도를 그대로 비추는 역할).

**자원 신호와 지속성**

- Claude가 계획의 기준으로 삼아야 할 실제 시간 제한과 토큰 제한을 보여 준다.
- 빨리 끝내야 하는지, 아니면 쓸 수 있는 자원을 다 써도 되는지 말해 준다.
- Claude가 [일찍 멈추면](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-fable-5-2) 피해야 할 멈춤의 종류를 명시하되, 필수 승인은 유지한다.
- 과제에 비해 너무 작은 자원 제한은 피하되, 안전장치로서의 엄격한 상한은 유지한다.

### 지침 적용하기

우리는 이 지침을 Claude Code에서 실행할 수 있는 [skill](https://github.com/anthropics/skills/tree/main/skills/claude-api)에도 담았다. `CLAUDE.md`와 skill 같은 Claude Code 지시문을 감사하려면 터미널에서 업데이트한 뒤 세션에서 다음을 실행한다.

```text
$ claude update
$ claude
> /doctor prompt-audit
```

[Claude Platform](https://platform.claude.com/) 위에 구축한 커스텀 하네스에서 프롬프트, 도구 설명, skill을 점검하려면 에이전트의 작업 디렉터리에서 다음 명령을 실행한다.

```text
$ claude update
$ claude
> /claude-api prompt-audit
```

하네스 코드 자체에 안티패턴이 있는지도 점검할 수 있다.

```text
> /claude-api harness-audit
```

우리는 고객지원 데스크 벤치마크에 여덟 가지 안티패턴을 하나씩 심고 각각에 맞는 감사를 실행했다. 감사 명령은 평균적으로 티켓당 비용을 약 23% 낮췄다(그림 10). 이 패턴들은 우리가 직접 심은 것이므로 예시로 받아들이기 바란다.

![두 개의 막대그래프. 티켓당 비용은 안티패턴이 있을 때 2.23센트, 감사 후 1.72센트로 23% 내려갔다. 정확도는 안티패턴이 있을 때 99.1%, 감사 후 99.9%로 0.8포인트 올랐다.](unhobbling-agent-harnesses/fig-10.png)

**그림 10** 고객지원 데스크 벤치마크에서 감사는 티켓당 비용을 약 23% 낮췄고 정확도는 약 0.8포인트 올랐다. 각 막대는 프롬프트 패턴 다섯 개와 하네스 패턴 세 개를 평균한 것이며, 각 패턴은 따로 주입하고 따로 측정했다.

우리는 이 지침이 일반적으로 유용하다고 보지만, 모든 하네스에 적용되지는 않을 수 있다. 자신의 하네스에 미치는 효과를 측정하려면, 감사가 제안한 변경을 적용하기 전과 후에 평가를 실행하고 점수와 비용을 비교하기 바란다. 여기서 다룬 지침의 범위 밖에 있는 하네스 문제를 찾으려면 Claude에게 말하게 하라.

무인 실행에서는 Claude에게 과제나 환경의 문제를 보고할 도구를 준다. 예를 들어 빠진 파일, 동작하지 않는 자격 증명, 오류 없이 실패하는 도구 같은 것이다. 이런 보고는 그렇지 않으면 놓쳤을 하네스 문제를 드러낼 수 있다. `/claude-api harness-audit`는 이 도구가 없는 무인 하네스에 이를 추가하라고 제안한다. 프로젝트가 보고를 보관하면 감사는 그것을 증거로 활용한다.

시간이 지나면 이 지침과 하네스 구조의 "골디락스" 구간은 Claude가 더 유능해질수록 달라진다. 이 명령들은 우리의 가장 좋은 현재 지침을 담도록 갱신되므로, 이 명령들을 계속 써서 프롬프트와 하네스를 Claude의 능력에 맞게 조정할 수 있다.
