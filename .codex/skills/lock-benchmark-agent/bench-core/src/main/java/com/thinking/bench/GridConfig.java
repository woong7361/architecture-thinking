package com.thinking.bench;

import java.time.Duration;
import java.util.Collections;
import java.util.List;

/**
 * 측정 설정. 도메인 지식이 아니라 툴의 설정이므로 기본값이 있고, 프로필은 도메인 지점만 더한다.
 *
 * 두 부하 축이 운영자가 아는 값이다. 초당 몇 건이 들어오는가와, 수요가 한 자리에 몇 건씩 쏠리는가다.
 * 충돌율은 축이 아니다. 그 둘과 임계 구역의 길이에서 나오는 측정값이다.
 *
 * @param arrivalRates       초당 요청 수의 목록. 설정에 박아 두는 값이고 모델이 정하지 않는다
 * @param groupSizes         한 자리를 함께 노리는 요청 수의 목록
 * @param sendFor            조건마다 요청을 보내는 시간. 보내는 건수는 속도에 따라 달라지고, 표본이 모자란
 *                           백분위는 비워져 인용이 막힌다. p99 를 쓰려면 표본 1,000건이 필요하므로
 *                           초당 50건 미만인 조건에서는 그 통계가 비는 것이 정상이다
 * @param runs               같은 조건을 몇 번 반복해 중앙값을 낼지
 * @param maxInFlight        동시에 떠 있도록 허용하는 요청 수의 상한. 넘으면 보내는 쪽이 밀리고 그 밀림이 기록된다
 * @param latencyBudget      이 시간을 넘긴 요청을 예산 초과로 센다
 * @param immediateThreshold synchronized처럼 대기 신호가 없는 전략에서 이 시간 미만의 진입을 즉시 진입으로 본다
 * @param spreadThresholdPct 반복 사이 산포가 이 비율을 넘는 통계는 표시한다
 * @param cellTimeLimit      한 조건의 실행 시간 상한
 */
public record GridConfig(List<Strategy> strategies, List<Integer> arrivalRates, List<Integer> groupSizes,
                         Duration sendFor, int runs, int maxInFlight, Duration latencyBudget,
                         Duration immediateThreshold, double spreadThresholdPct, Duration cellTimeLimit) {

    public static GridConfig defaults() {
        return new GridConfig(List.of(Strategy.values()), List.of(10, 100, 1000), List.of(1, 2, 10, 30),
                Duration.ofSeconds(20), 3, 256, Duration.ofMillis(200), Duration.ofMillis(1), 10.0,
                Duration.ofMinutes(5));
    }

    /** 요청 사이 간격. 초당 요청 수의 역수다. */
    public long intervalNanos(int arrivalRate) {
        return Math.round(1_000_000_000.0 / Math.max(1, arrivalRate));
    }

    /** 그 속도로 보내는 시간 동안 들어가는 요청 수. */
    public int plannedRequests(int arrivalRate) {
        double seconds = sendFor.toNanos() / 1_000_000_000.0;
        return Math.max(1, (int) Math.ceil(arrivalRate * seconds));
    }

    /** reset 이 준비해야 하는 자리의 수. 가장 빠른 속도와 가장 작은 쏠림이 가장 많은 자리를 쓴다. */
    public int keysNeeded() {
        int fastest = arrivalRates.stream().mapToInt(Integer::intValue).max().orElse(1);
        int smallest = groupSizes.stream().mapToInt(Integer::intValue).min().orElse(1);
        return KeyPlan.keyCount(plannedRequests(fastest), smallest);
    }

    public GridConfig withStrategies(List<Strategy> value) {
        return new GridConfig(value, arrivalRates, groupSizes, sendFor, runs, maxInFlight, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withArrivalRates(List<Integer> value) {
        return new GridConfig(strategies, value, groupSizes, sendFor, runs, maxInFlight, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withGroupSizes(List<Integer> value) {
        return new GridConfig(strategies, arrivalRates, value, sendFor, runs, maxInFlight, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withSendFor(Duration value) {
        return new GridConfig(strategies, arrivalRates, groupSizes, value, runs, maxInFlight, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withRuns(int value) {
        return new GridConfig(strategies, arrivalRates, groupSizes, sendFor, value, maxInFlight, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withMaxInFlight(int value) {
        return new GridConfig(strategies, arrivalRates, groupSizes, sendFor, runs, value, latencyBudget,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withLatencyBudget(Duration value) {
        return new GridConfig(strategies, arrivalRates, groupSizes, sendFor, runs, maxInFlight, value,
                immediateThreshold, spreadThresholdPct, cellTimeLimit);
    }

    public GridConfig withCellTimeLimit(Duration value) {
        return new GridConfig(strategies, arrivalRates, groupSizes, sendFor, runs, maxInFlight, latencyBudget,
                immediateThreshold, spreadThresholdPct, value);
    }

    public List<Integer> arrivalRatesSorted() {
        List<Integer> copy = new java.util.ArrayList<>(arrivalRates);
        Collections.sort(copy);
        return copy;
    }
}
