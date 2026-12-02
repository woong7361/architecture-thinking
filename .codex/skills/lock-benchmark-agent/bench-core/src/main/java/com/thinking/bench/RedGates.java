package com.thinking.bench;

import com.thinking.bench.adapter.NoLockAdapter;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

/**
 * 픽스처가 맞는지를 실행으로 가리는 게이트. 전략 없이 돌린다.
 *
 * 결과는 통과, 탈락, 미판정 셋이다. 게이트 자체가 돌지 못한 것을 탈락으로 적으면 게이트 고장이 산출물의 탈락으로
 * 보이므로 따로 둔다.
 */
public final class RedGates {
    public enum Status { PASS, FAIL, UNMEASURED }

    public record GateResult(String gate, Status status, String detail) {
        public boolean passed() {
            return status == Status.PASS;
        }
    }

    private RedGates() {
    }

    /** 충돌율 100%, 전략 없음에서 불변식이 깨져야 한다. 안 깨지면 경쟁하지 않는 자리거나 불변식이 관찰되지 않는 것이다. */
    public static <C> GateResult breaksAtFullConflict(BenchmarkFixture<C> fixture, int contention, GridConfig config) {
        try {
            CellSample sample = new CellRunner(config)
                    .run(fixture, new Cell(Strategy.NONE, contention, 1.0), new NoLockAdapter());
            return sample.violations() > 0
                    ? new GateResult("breaks_at_full_conflict", Status.PASS,
                            sample.violations() + " violations in " + sample.rounds() + " rounds")
                    : new GateResult("breaks_at_full_conflict", Status.FAIL,
                            "no violation in " + sample.rounds() + " rounds without a lock");
        } catch (Exception e) {
            return new GateResult("breaks_at_full_conflict", Status.UNMEASURED, describe(e));
        }
    }

    /** 충돌율 0%, 전략 없음에서 불변식이 깨지지 않아야 한다. 깨지면 request가 다른 키를 만든다고 해 놓고 같은 자원을 건드린 것이다. */
    public static <C> GateResult holdsAtZeroConflict(BenchmarkFixture<C> fixture, int contention, GridConfig config) {
        try {
            CellSample sample = new CellRunner(config)
                    .run(fixture, new Cell(Strategy.NONE, contention, 0.0), new NoLockAdapter());
            return sample.violations() == 0
                    ? new GateResult("holds_at_zero_conflict", Status.PASS, "no violation in " + sample.rounds() + " rounds")
                    : new GateResult("holds_at_zero_conflict", Status.FAIL,
                            sample.violations() + " violations with distinct keys: " + sample.violationDetail());
        } catch (Exception e) {
            return new GateResult("holds_at_zero_conflict", Status.UNMEASURED, describe(e));
        }
    }

    /** request가 만들 수 있는 모든 키를 경합 없이 차례로 호출했을 때 실패가 0이어야 한다. reset이 선행 데이터를 다 준비했는지가 여기서 갈린다. */
    public static <C> GateResult sequential(BenchmarkFixture<C> fixture, int keyCount) {
        try {
            fixture.reset();
            for (int k = 0; k < keyCount; k++) {
                C request = fixture.request(k, 0);
                try {
                    fixture.invoke(request);
                } catch (Exception e) {
                    return new GateResult("sequential", Status.FAIL,
                            "keyIndex " + k + " failed without contention: " + describe(e));
                }
            }
            InvariantResult invariant = fixture.check();
            return invariant.holds()
                    ? new GateResult("sequential", Status.PASS, keyCount + " keys invoked in sequence")
                    : new GateResult("sequential", Status.FAIL,
                            "invariant broken without contention: " + invariant.detail());
        } catch (Exception e) {
            return new GateResult("sequential", Status.UNMEASURED, describe(e));
        }
    }

    /** 세 게이트를 한 번에 돌린다. 경합은 격자의 최대값, 키 수는 그 경합의 0% 배정이 쓰는 수다. */
    /**
     * 대상에 그 방식의 코드가 있다고 추출기가 말한 전략마다, 픽스처가 변형을 제공하고 그것이 불변식을 지키는지 본다.
     *
     * 이 점검이 격자가 아니라 게이트에 있는 이유가 있다. 격자에서 드러나면 픽스처는 이미 닫혀 있어 고칠 루프가
     * 없고, 빈 칸과 이유만 남는다. 실제로 그렇게 두 전략이 조용히 빠졌다. 판정은 그것을 고칠 수 있는 루프 안에서
     * 내려야 한다.
     */
    public static <C> GateResult variant(BenchmarkFixture<C> fixture, Strategy strategy, GridConfig config) {
        if (strategy.kind() != Strategy.Kind.VARIANT) {
            return new GateResult("variant", Status.UNMEASURED,
                    strategy + " 는 변형으로 붙는 전략이 아니다");
        }
        if (fixture.variant(strategy).isEmpty()) {
            return new GateResult("variant", Status.FAIL,
                    strategy + ": 대상에 그 방식의 코드가 있는데 픽스처가 변형을 제공하지 않는다");
        }
        // 변형이 도는지만 보므로 작게 돌린다. 이 전략의 비용을 재는 것은 격자의 일이다.
        int contention = config.contentions().stream().mapToInt(Integer::intValue).min().orElse(2);
        GridConfig probe = config.withMinRequests(Math.max(20, contention * 10)).withRuns(1);
        try {
            CellSample sample = new CellRunner(probe).run(fixture, new Cell(strategy, contention, 1.0), null);
            long succeeded = sample.outcomes().stream().filter(Outcome::success).count();
            if (sample.violations() > 0) {
                return new GateResult("variant", Status.FAIL,
                        strategy + ": 변형이 불변식을 어겼다. " + sample.violations() + "건, "
                                + sample.violationDetail());
            }
            if (succeeded == 0) {
                return new GateResult("variant", Status.FAIL,
                        strategy + ": 변형 호출이 하나도 성공하지 못했다. " + sample.outcomes().size() + "건 전부 실패");
            }
            return new GateResult("variant", Status.PASS,
                    strategy + ": " + succeeded + "/" + sample.outcomes().size() + "건 성공, 위반 0");
        } catch (Exception e) {
            return new GateResult("variant", Status.UNMEASURED, strategy + ": " + describe(e));
        }
    }

    /**
     * 세 빨간불과, 기대 목록에 든 전략마다의 변형 점검을 함께 돌린다.
     *
     * @param expected 대상에 그 방식의 코드가 있다고 추출기가 말한 전략. 비어 있으면 변형 점검을 돌리지 않는다
     */
    public static <C> List<GateResult> all(BenchmarkFixture<C> fixture, GridConfig config,
                                           Collection<Strategy> expected) {
        int contention = config.contentions().stream().mapToInt(Integer::intValue).max().orElse(2);
        int keyCount = KeyPlan.keyCount(KeyPlan.assign(contention, 0.0));
        List<GateResult> results = new ArrayList<>();
        results.add(sequential(fixture, keyCount));
        results.add(breaksAtFullConflict(fixture, contention, config));
        results.add(holdsAtZeroConflict(fixture, contention, config));
        for (Strategy strategy : expected) {
            results.add(variant(fixture, strategy, config));
        }
        return results;
    }

    private static String describe(Exception e) {
        return e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage());
    }
}
