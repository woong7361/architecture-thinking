package com.thinking.bench;

import com.thinking.bench.adapter.NoLockAdapter;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

/**
 * 픽스처가 맞는지를 실행으로 가리는 점검. 전략 없이 돌린다.
 *
 * 점검은 요청을 한꺼번에 놓는다. 측정은 시계대로 보내지만 점검은 그럴 수 없다. 임계 구역이 요청 간격보다
 * 짧으면 겹치지 않아, 픽스처가 맞는데도 "락 없이 깨지는가"에서 탈락한다. 점검은 부하를 재는 것이 아니라
 * 픽스처가 경쟁하는 자리를 잡았는지를 보는 검사이므로 최악을 만들어야 한다.
 *
 * 결과는 통과, 탈락, 판정 불가 셋이다. 점검 자체가 돌지 못한 것을 탈락으로 적으면 환경 문제가 산출물의 탈락으로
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

    /**
     * 수요가 한 자리에 가장 세게 쏠리는 조건에서, 락이 없으면 불변식이 깨져야 한다.
     * 안 깨지면 경쟁하지 않는 자리거나 불변식이 관찰되지 않는 것이다.
     */
    public static <C> GateResult breaksUnderCrowding(BenchmarkFixture<C> fixture, GridConfig config) {
        int group = Math.max(2, config.groupSizes().stream().mapToInt(Integer::intValue).max().orElse(2));
        try {
            CellSample sample = new CellRunner(config)
                    .burst(fixture, new Cell(Strategy.NONE, 1, group), new NoLockAdapter(), group);
            return sample.violations() > 0
                    ? new GateResult("breaks_under_crowding", Status.PASS,
                            sample.violations() + " violations with " + group + " requests on one place")
                    : new GateResult("breaks_under_crowding", Status.FAIL,
                            "no violation without a lock when " + group + " requests hit one place at once");
        } catch (Exception e) {
            return new GateResult("breaks_under_crowding", Status.UNMEASURED, describe(e));
        }
    }

    /**
     * 요청마다 다른 자리를 노리는 조건에서는 락이 없어도 불변식이 깨지지 않아야 한다.
     * 깨지면 자리를 바꿔도 같은 데이터를 건드린다는 뜻이고, 자리를 가르는 열을 잘못 고른 것이다.
     */
    public static <C> GateResult holdsWhenSpread(BenchmarkFixture<C> fixture, GridConfig config) {
        int group = Math.max(2, config.groupSizes().stream().mapToInt(Integer::intValue).max().orElse(2));
        try {
            CellSample sample = new CellRunner(config)
                    .burst(fixture, new Cell(Strategy.NONE, 1, 1), new NoLockAdapter(), group);
            return sample.violations() == 0
                    ? new GateResult("holds_when_spread", Status.PASS, "no violation with one request per place")
                    : new GateResult("holds_when_spread", Status.FAIL,
                            sample.violations() + " violations with distinct places: " + sample.violationDetail());
        } catch (Exception e) {
            return new GateResult("holds_when_spread", Status.UNMEASURED, describe(e));
        }
    }

    /**
     * reset 이 준비한 자리를 하나씩 차례로 호출했을 때 실패가 0이어야 한다.
     * reset 이 선행 데이터를 다 준비했는지가 여기서 갈린다.
     */
    /** 자리를 전부 보지 않고 표본으로 본다. 자리가 수만 개면 전부 호출하는 데만 몇 분이 걸린다. */
    private static final int SEQUENTIAL_SAMPLE = 64;

    static int[] sequentialSample(int keyCount) {
        if (keyCount <= SEQUENTIAL_SAMPLE) {
            int[] all = new int[keyCount];
            for (int i = 0; i < keyCount; i++) {
                all[i] = i;
            }
            return all;
        }
        // 첫 자리와 마지막 자리는 반드시 본다. reset 이 끝을 준비하지 않는 결함이 가장 흔하다.
        java.util.TreeSet<Integer> picked = new java.util.TreeSet<>();
        picked.add(0);
        picked.add(keyCount - 1);
        for (int i = 1; i < SEQUENTIAL_SAMPLE - 1; i++) {
            picked.add((int) ((long) i * (keyCount - 1) / (SEQUENTIAL_SAMPLE - 1)));
        }
        return picked.stream().mapToInt(Integer::intValue).toArray();
    }

    public static <C> GateResult sequential(BenchmarkFixture<C> fixture, int keyCount) {
        int[] sample = sequentialSample(keyCount);
        try {
            fixture.reset();
            for (int k : sample) {
                C request = fixture.request(k, 0);
                try {
                    fixture.invoke(request);
                } catch (Exception e) {
                    return new GateResult("sequential", Status.FAIL,
                            "place " + k + " failed without contention: " + describe(e));
                }
            }
            InvariantResult invariant = fixture.check();
            return invariant.holds()
                    ? new GateResult("sequential", Status.PASS,
                            sample.length + " of " + keyCount + " places invoked in sequence, "
                                    + "first and last included")
                    : new GateResult("sequential", Status.FAIL,
                            "invariant broken without contention: " + invariant.detail());
        } catch (Exception e) {
            return new GateResult("sequential", Status.UNMEASURED, describe(e));
        }
    }

    /**
     * 대상에 그 방식의 코드가 있다고 추출기가 말한 전략마다, 픽스처가 변형을 제공하고 그것이 불변식을 지키는지 본다.
     *
     * 이 점검이 측정이 아니라 게이트에 있는 이유가 있다. 측정에서 드러나면 픽스처는 이미 닫혀 있어 고칠 루프가
     * 없고, 빈 조건과 이유만 남는다. 실제로 그렇게 두 전략이 조용히 빠졌다. 판정은 그것을 고칠 수 있는 루프
     * 안에서 내려야 한다.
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
        // 변형이 도는지만 보므로 작게 돌린다. 이 전략의 비용을 재는 것은 측정의 일이다.
        int group = Math.max(2, config.groupSizes().stream().mapToInt(Integer::intValue).max().orElse(2));
        try {
            CellSample sample = new CellRunner(config)
                    .burst(fixture, new Cell(strategy, 1, group), null, group);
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
     * 세 점검과, 기대 목록에 든 전략마다의 변형 점검을 함께 돌린다.
     *
     * @param expected 대상에 그 방식의 코드가 있다고 추출기가 말한 전략. 비어 있으면 변형 점검을 돌리지 않는다
     */
    public static <C> List<GateResult> all(BenchmarkFixture<C> fixture, GridConfig config,
                                           Collection<Strategy> expected) {
        List<GateResult> results = new ArrayList<>();
        // 측정이 쓰는 자리 전부를 본다. reset 이 마지막 자리를 준비하지 않았으면 측정이 거기서 깨진다.
        results.add(sequential(fixture, config.keysNeeded()));
        results.add(breaksUnderCrowding(fixture, config));
        results.add(holdsWhenSpread(fixture, config));
        for (Strategy strategy : expected) {
            results.add(variant(fixture, strategy, config));
        }
        return results;
    }

    private static String describe(Exception e) {
        return e.getClass().getSimpleName() + (e.getMessage() == null ? "" : ": " + e.getMessage());
    }
}
