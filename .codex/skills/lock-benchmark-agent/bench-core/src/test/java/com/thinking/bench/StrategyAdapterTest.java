package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.thinking.bench.adapter.NoLockAdapter;
import com.thinking.bench.adapter.ReentrantLockAdapter;
import com.thinking.bench.adapter.SynchronizedAdapter;
import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * JVM 안 전략 둘이 같은 픽스처에서 불변식을 지키고, 충돌을 보고하는지 본다.
 *
 * 요청을 한꺼번에 놓는 방식을 쓴다. 시계대로 보내면 메모리에서 끝나는 임계 구역이 요청 간격보다 짧아 겹치지
 * 않으므로, 락이 있는지 없는지가 결과에 드러나지 않는다.
 */
class StrategyAdapterTest {
    private static final int BURST = 8;
    private static final GridConfig CONFIG = GridConfig.defaults()
            .withRuns(1);

    @Test
    void withoutALockTheInvariantBreaksUnderFullConflict() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG)
                .burst(CounterFixture.correct(), new Cell(Strategy.NONE, 1, BURST), new NoLockAdapter(), BURST);
        assertTrue(sample.violations() > 0);
    }

    @Test
    void synchronizedKeepsTheInvariantAndReportsWaiting() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG).burst(CounterFixture.correct(),
                new Cell(Strategy.SYNCHRONIZED, 1, BURST), new SynchronizedAdapter(Duration.ofNanos(100_000)), BURST);
        assertEquals(0, sample.violations());
        long waited = sample.outcomes().stream().filter(o -> !o.immediate()).count();
        assertTrue(waited > 0, "ten requests on one key must make someone wait");
        assertTrue(sample.outcomes().stream().allMatch(Outcome::success));
    }

    @Test
    void reentrantLockKeepsTheInvariantAndReportsWaiting() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG).burst(CounterFixture.correct(),
                new Cell(Strategy.REENTRANT_LOCK, 1, BURST), new ReentrantLockAdapter(false), BURST);
        assertEquals(0, sample.violations());
        assertTrue(sample.outcomes().stream().anyMatch(o -> !o.immediate()));
    }

    @Test
    void distinctKeysDoNotWaitOnEachOther() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG).burst(CounterFixture.correct(),
                new Cell(Strategy.REENTRANT_LOCK, 1, 1), new ReentrantLockAdapter(false), BURST);
        assertEquals(0, sample.violations());
        assertTrue(sample.outcomes().stream().allMatch(Outcome::immediate));
    }

    @Test
    void variantStrategyWithoutAFixtureVariantIsReportedAsUnsupported() {
        try {
            new CellRunner(CONFIG).burst(CounterFixture.correct(),
                    new Cell(Strategy.PESSIMISTIC, 1, BURST), null, BURST);
        } catch (UnsupportedStrategyException e) {
            assertTrue(e.getMessage().contains("PESSIMISTIC"));
            assertEquals(EmptyReason.ABSENT_IN_TARGET, e.code());
            return;
        } catch (InterruptedException e) {
            throw new AssertionError(e);
        }
        throw new AssertionError("expected UnsupportedStrategyException");
    }

    @Test
    void aggregatedCellCarriesTheDistributionAndTheConflictSignal() throws InterruptedException {
        GridConfig config = CONFIG.withRuns(2);
        CellRunner runner = new CellRunner(config);
        Cell cell = new Cell(Strategy.REENTRANT_LOCK, 1, 1000);
        ReentrantLockAdapter adapter = new ReentrantLockAdapter(false);
        List<CellSample> samples = List.of(
                runner.burst(CounterFixture.correct(), cell, adapter, 1000),
                runner.burst(CounterFixture.correct(), cell, adapter, 1000));
        CellResult result = CellResult.aggregate(samples, config, adapter.reportsWait());
        assertEquals(2000, result.requests());
        assertEquals(2, result.runs());
        assertTrue(result.insufficient().isEmpty(), "1000 requests per run suffice for p99");
        assertTrue(result.latency().get("p99") >= result.latency().get("p50"));
        assertTrue(result.observedConflict() > 0.5);
        assertEquals(1, result.places(), "1000건이 한 자리에 몰리면 자리는 하나다");
        assertTrue(result.attempts().get("total") > 0, "요청마다의 재시도 횟수가 집계된다");
        assertEquals(0.0, result.failureRate());
        assertTrue(result.waitMs().get("share") > 0.0);
        String json = Json.write(result.toJson());
        assertTrue(json.contains("\"p99\""));
        assertTrue(json.contains("\"histogram\""));
        assertTrue(result.summaryLine().startsWith("BENCH_SUMMARY strategy=REENTRANT_LOCK"));
    }
}
