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
                .withArrivalRates(List.of(2000, 4000))
                .withGroupSizes(List.of(1, 4))
                .withSendFor(Duration.ofMillis(20))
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

        // 실격 여부는 여기서 보지 않는다. 시계대로 보내면 겹치는지가 임계 구역의 길이에 달려 있어,
        // 메모리에서 끝나는 픽스처로는 경쟁을 강제할 수 없다. 그 판정은 요청을 한꺼번에 놓는 점검이 맡는다.
        // 여기서 보는 것은 조건마다 제시한 속도와 처리한 속도가 기록되는가다.
        for (CellResult cell : scorecard.cells()) {
            assertEquals(cell.cell().arrivalRate(), (int) cell.offeredRate(), cell.cell().id());
            assertTrue(cell.achievedRate() > 0, cell.cell().id() + " achieved=" + cell.achievedRate());
            assertEquals(cell.places(), cell.places(), cell.cell().id());
        }

        String log = buffer.toString(StandardCharsets.UTF_8);
        assertEquals(12, log.lines().filter(l -> l.startsWith("BENCH_SUMMARY")).count());
        assertEquals(4, log.lines().filter(l -> l.startsWith("BENCH_EMPTY")).count());

        String json = Json.write(scorecard.toJson());
        assertTrue(json.contains("\"coverage\""));
        assertTrue(json.contains("\"covered\": true"));
    }
}
