package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

class CellResultTest {
    private static final GridConfig CONFIG = GridConfig.defaults().withLatencyBudget(Duration.ofMillis(200));
    private static final Cell CELL = new Cell(Strategy.NONE, 10, 1);

    /** 지연이 1ms 부터 n ms 까지 고르게 깔린 실행 하나. 최대값은 끝에 따로 준다. */
    private static CellSample sample(int n, double maxMillis) {
        List<Outcome> outcomes = new ArrayList<>();
        for (int i = 1; i <= n; i++) {
            double ms = i == n ? maxMillis : i;
            outcomes.add(new Outcome(Outcome.Kind.OK, 0L, (long) (ms * 1_000_000), true, 0, 0L, null));
        }
        return new CellSample(CELL, outcomes, 0, "", n * 100.0, List.of(0.0), 0L, n, false, 0);
    }

    @Test
    void percentile_short_per_run_is_taken_from_pooled_runs() {
        // 실행 하나는 200건이라 p99 가 비지만, 다섯을 합치면 1,000건이라 p99 를 낼 수 있다.
        List<CellSample> runs = new ArrayList<>();
        for (int i = 0; i < 5; i++) {
            runs.add(sample(200, 200));
        }
        CellResult result = CellResult.aggregate(runs, CONFIG, false);
        assertFalse(Double.isNaN(result.latency().get("p99")), "pooled p99 is present");
        assertEquals(List.of("p99"), result.pooled());
        assertTrue(result.insufficient().isEmpty());
        assertFalse(Double.isNaN(result.latency().get("tail_ratio")));
    }

    @Test
    void percentile_short_even_when_pooled_stays_empty() {
        List<CellSample> runs = List.of(sample(200, 200), sample(200, 200), sample(200, 200));
        CellResult result = CellResult.aggregate(runs, CONFIG, false);
        assertTrue(Double.isNaN(result.latency().get("p99")));
        assertEquals(List.of("p99"), result.insufficient());
        assertTrue(result.pooled().isEmpty());
    }

    @Test
    void max_spread_is_recorded_but_never_flagged() {
        // 최대값만 실행마다 열 배 다르고 나머지 분포는 같다.
        List<CellSample> runs = List.of(sample(2000, 50), sample(2000, 500), sample(2000, 5000));
        CellResult result = CellResult.aggregate(runs, CONFIG, false);
        assertTrue(result.spreadPct().get("max") > CONFIG.spreadThresholdPct());
        assertFalse(result.spreadExceeded().contains("max"));
        assertFalse(result.spreadExceeded().contains("p50"));
    }
}
