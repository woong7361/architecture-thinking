package com.thinking.bench;

import java.time.Duration;
import java.util.List;

/**
 * 격자 설정. 도메인 지식이 아니라 툴의 설정이므로 기본값이 있고, 프로필은 도메인 지점만 더한다.
 *
 * @param minRequests        칸마다 모아야 하는 최소 요청 수. p99 위에 표본 10건을 두려면 1,000이 필요하다
 * @param runs               같은 칸을 몇 번 반복해 중앙값을 낼지
 * @param latencyBudget      이 시간을 넘긴 요청을 예산 초과로 센다
 * @param immediateThreshold synchronized처럼 대기 신호가 없는 전략에서 이 시간 미만의 진입을 즉시 진입으로 본다
 * @param spreadThresholdPct 반복 사이 산포가 이 비율을 넘는 통계는 표시한다
 * @param cellTimeLimit      한 칸의 실행 시간 상한
 */
public record GridConfig(List<Strategy> strategies, List<Integer> contentions, List<Double> conflictRates,
                         int minRequests, int runs, Duration latencyBudget, Duration immediateThreshold,
                         double spreadThresholdPct, Duration cellTimeLimit) {

    public static GridConfig defaults() {
        return new GridConfig(List.of(Strategy.values()), List.of(2, 10, 30), List.of(0.0, 0.1, 0.5, 1.0),
                1000, 3, Duration.ofMillis(200), Duration.ofMillis(1), 10.0, Duration.ofMinutes(5));
    }

    /** 회차 수를 경합 수에 반비례로 잡아 칸마다 표본이 비슷해지게 한다. */
    public int roundsFor(int contention) {
        return (int) Math.ceil((double) minRequests / contention);
    }

    public GridConfig withStrategies(List<Strategy> value) {
        return new GridConfig(value, contentions, conflictRates, minRequests, runs, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withContentions(List<Integer> value) {
        return new GridConfig(strategies, value, conflictRates, minRequests, runs, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withConflictRates(List<Double> value) {
        return new GridConfig(strategies, contentions, value, minRequests, runs, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withMinRequests(int value) {
        return new GridConfig(strategies, contentions, conflictRates, value, runs, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withRuns(int value) {
        return new GridConfig(strategies, contentions, conflictRates, minRequests, value, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withLatencyBudget(Duration value) {
        return new GridConfig(strategies, contentions, conflictRates, minRequests, runs, value,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withCellTimeLimit(Duration value) {
        return new GridConfig(strategies, contentions, conflictRates, minRequests, runs, latencyBudget,
                immediateThreshold, spreadThresholdPct, value);
    }
}
