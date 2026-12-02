package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.util.List;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;

class LatencyStatsTest {
    @Test
    void percentilesFollowNearestRankOnAThousandSamples() {
        List<Double> millis = IntStream.rangeClosed(1, 1000).mapToObj(i -> (double) i).toList();
        LatencyStats stats = LatencyStats.of(millis, Duration.ofMillis(200));
        assertEquals(1.0, stats.min());
        assertEquals(500.0, stats.p50());
        assertEquals(900.0, stats.p90());
        assertEquals(950.0, stats.p95());
        assertEquals(990.0, stats.p99());
        assertEquals(1000.0, stats.max());
        assertEquals(500.5, stats.mean());
        assertEquals(0.8, stats.overBudgetRate(), 1e-9);
        assertEquals(990.0 / 500.0, stats.tailRatio(), 1e-9);
        assertTrue(stats.insufficient().isEmpty());
    }

    @Test
    void tailPercentilesAreWithheldWhenTheSampleIsSmall() {
        List<Double> millis = IntStream.rangeClosed(1, 100).mapToObj(i -> (double) i).toList();
        LatencyStats stats = LatencyStats.of(millis, Duration.ofMillis(200));
        assertEquals(90.0, stats.p90());
        assertTrue(Double.isNaN(stats.p95()));
        assertTrue(Double.isNaN(stats.p99()));
        assertTrue(Double.isNaN(stats.tailRatio()));
        assertEquals(List.of("p95", "p99"), stats.insufficient());
    }

    @Test
    void histogramCountsEverySampleOnce() {
        List<Double> millis = List.of(0.5, 3.0, 7.0, 15.0, 30.0, 70.0, 150.0, 300.0, 700.0, 5000.0);
        LatencyStats stats = LatencyStats.of(millis, Duration.ofMillis(200));
        long total = 0;
        for (long count : stats.histogram()) {
            total += count;
            assertEquals(1, count);
        }
        assertEquals(10, total);
    }
}
