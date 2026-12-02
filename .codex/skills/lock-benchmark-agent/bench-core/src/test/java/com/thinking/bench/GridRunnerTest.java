package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.thinking.bench.adapter.NoLockAdapter;
import com.thinking.bench.adapter.ReentrantLockAdapter;
import com.thinking.bench.adapter.SynchronizedAdapter;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class GridRunnerTest {
    @Test
    void everyCellIsEitherMeasuredOrEmptyWithAReason() throws InterruptedException {
        GridConfig config = GridConfig.defaults()
                .withStrategies(List.of(Strategy.NONE, Strategy.SYNCHRONIZED, Strategy.REENTRANT_LOCK, Strategy.PESSIMISTIC))
                .withContentions(List.of(2, 4))
                .withConflictRates(List.of(0.0, 1.0))
                .withMinRequests(100)
                .withRuns(2);
        Map<Strategy, LockAdapter> adapters = Map.of(
                Strategy.NONE, new NoLockAdapter(),
                Strategy.SYNCHRONIZED, new SynchronizedAdapter(Duration.ofNanos(100_000)),
                Strategy.REENTRANT_LOCK, new ReentrantLockAdapter(false));
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        GridRunner.Scorecard scorecard = new GridRunner(config, new PrintStream(buffer, true, StandardCharsets.UTF_8))
                .run(CounterFixture.correct(), adapters, Map.of("jvm", System.getProperty("java.version")));

        assertEquals(16, scorecard.expected());
        assertEquals(12, scorecard.cells().size());
        assertEquals(4, scorecard.empty().size());
        assertTrue(scorecard.covered());
        assertTrue(scorecard.empty().stream().allMatch(e -> e.cell().strategy() == Strategy.PESSIMISTIC));
        assertTrue(scorecard.empty().stream().allMatch(e -> e.code() == EmptyReason.ABSENT_IN_TARGET));
        assertTrue(scorecard.empty().stream().allMatch(e -> e.detail().contains("no variant")));

        // 전략 없음은 100%에서 실격이고 0%에서는 아니다. 락 전략은 둘 다 실격이 아니다.
        for (CellResult cell : scorecard.cells()) {
            boolean shouldBreak = cell.cell().strategy() == Strategy.NONE && cell.cell().conflictRate() == 1.0;
            assertEquals(shouldBreak, cell.disqualified(), cell.cell().id());
        }

        String log = buffer.toString(StandardCharsets.UTF_8);
        assertEquals(12, log.lines().filter(l -> l.startsWith("BENCH_SUMMARY")).count());
        assertEquals(4, log.lines().filter(l -> l.startsWith("BENCH_EMPTY")).count());

        String json = Json.write(scorecard.toJson());
        assertTrue(json.contains("\"coverage\""));
        assertTrue(json.contains("\"covered\": true"));
    }
}
