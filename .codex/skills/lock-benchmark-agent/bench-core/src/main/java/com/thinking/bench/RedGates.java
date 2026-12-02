package com.thinking.bench;

import com.thinking.bench.adapter.NoLockAdapter;
import java.util.ArrayList;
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
    public static <C> List<GateResult> all(BenchmarkFixture<C> fixture, GridConfig config) {
        int contention = config.contentions().stream().mapToInt(Integer::intValue).max().orElse(2);
        int keyCount = KeyPlan.keyCount(KeyPlan.assign(contention, 0.0));
        List<GateResult> results = new ArrayList<>();
        results.add(sequential(fixture, keyCount));
        results.add(breaksAtFullConflict(fixture, contention, config));
        results.add(holdsAtZeroConflict(fixture, contention, config));
        return results;
    }

    private static String describe(Exception e) {
        return e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage());
    }
}
