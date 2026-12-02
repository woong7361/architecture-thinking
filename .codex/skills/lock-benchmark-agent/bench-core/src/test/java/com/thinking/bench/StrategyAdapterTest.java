package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.thinking.bench.adapter.NoLockAdapter;
import com.thinking.bench.adapter.ReentrantLockAdapter;
import com.thinking.bench.adapter.SynchronizedAdapter;
import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;

/** JVM 안 전략 둘이 같은 픽스처에서 불변식을 지키고, 충돌을 보고하는지 본다. */
class StrategyAdapterTest {
    private static final GridConfig CONFIG = GridConfig.defaults()
            .withMinRequests(200)
            .withRuns(1);

    @Test
    void withoutALockTheInvariantBreaksUnderFullConflict() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG)
                .run(CounterFixture.correct(), new Cell(Strategy.NONE, 10, 1.0), new NoLockAdapter());
        assertTrue(sample.violations() > 0);
    }

    @Test
    void synchronizedKeepsTheInvariantAndReportsWaiting() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG).run(CounterFixture.correct(),
                new Cell(Strategy.SYNCHRONIZED, 10, 1.0), new SynchronizedAdapter(Duration.ofNanos(100_000)));
        assertEquals(0, sample.violations());
        long waited = sample.outcomes().stream().filter(o -> !o.immediate()).count();
        assertTrue(waited > 0, "ten requests on one key must make someone wait");
        assertTrue(sample.outcomes().stream().allMatch(Outcome::success));
    }

    @Test
    void reentrantLockKeepsTheInvariantAndReportsWaiting() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG).run(CounterFixture.correct(),
                new Cell(Strategy.REENTRANT_LOCK, 10, 1.0), new ReentrantLockAdapter(false));
        assertEquals(0, sample.violations());
        assertTrue(sample.outcomes().stream().anyMatch(o -> !o.immediate()));
    }

    @Test
    void distinctKeysDoNotWaitOnEachOther() throws InterruptedException {
        CellSample sample = new CellRunner(CONFIG).run(CounterFixture.correct(),
                new Cell(Strategy.REENTRANT_LOCK, 10, 0.0), new ReentrantLockAdapter(false));
        assertEquals(0, sample.violations());
        assertTrue(sample.outcomes().stream().allMatch(Outcome::immediate));
    }

    @Test
    void variantStrategyWithoutAFixtureVariantIsReportedAsUnsupported() {
        try {
            new CellRunner(CONFIG).run(CounterFixture.correct(), new Cell(Strategy.PESSIMISTIC, 2, 1.0), null);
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
        GridConfig config = CONFIG.withRuns(2).withMinRequests(1000);
        CellRunner runner = new CellRunner(config);
        Cell cell = new Cell(Strategy.REENTRANT_LOCK, 10, 1.0);
        ReentrantLockAdapter adapter = new ReentrantLockAdapter(false);
        List<CellSample> samples = List.of(
                runner.run(CounterFixture.correct(), cell, adapter),
                runner.run(CounterFixture.correct(), cell, adapter));
        CellResult result = CellResult.aggregate(samples, config, adapter.reportsWait());
        assertEquals(2000, result.requests());
        assertEquals(2, result.runs());
        assertTrue(result.insufficient().isEmpty(), "1000 requests per run suffice for p99");
        assertTrue(result.latency().get("p99") >= result.latency().get("p50"));
        assertTrue(result.observedConflict() > 0.5);
        assertEquals(1.0, result.designedConflict());
        assertEquals(0.0, result.failureRate());
        assertTrue(result.waitMs().get("share") > 0.0);
        String json = Json.write(result.toJson());
        assertTrue(json.contains("\"p99\""));
        assertTrue(json.contains("\"histogram\""));
        assertTrue(result.summaryLine().startsWith("BENCH_SUMMARY strategy=REENTRANT_LOCK"));
    }
}
