package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.thinking.bench.adapter.NoLockAdapter;
import com.thinking.bench.adapter.ReentrantLockAdapter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class BenchHarnessTest {
    @TempDir
    Path dir;

    @AfterEach
    void clearProperties() {
        for (String key : new String[] {"bench.mode", "bench.out", "bench.contentions", "bench.rates",
                "bench.minRequests", "bench.runs"}) {
            System.clearProperty(key);
        }
    }

    @Test
    void gatesModeWritesGatesOnly() throws Exception {
        System.setProperty("bench.mode", "gates");
        System.setProperty("bench.out", dir.resolve("gates.json").toString());
        System.setProperty("bench.contentions", "2,4");
        System.setProperty("bench.minRequests", "100");

        BenchHarness.Result result = BenchHarness.run(CounterFixture.correct(),
                Map.of(Strategy.NONE, new NoLockAdapter()), Map.of());

        assertTrue(result.gatesPassed());
        assertNull(result.scorecard());
        String json = Files.readString(result.written());
        assertTrue(json.contains("\"gates\""));
        assertTrue(!json.contains("\"cells\""));
    }

    @Test
    void bothModeRunsTheGridOnlyWhenGatesPass() throws Exception {
        System.setProperty("bench.mode", "both");
        System.setProperty("bench.out", dir.resolve("both.json").toString());
        System.setProperty("bench.contentions", "2");
        System.setProperty("bench.rates", "1.0");
        System.setProperty("bench.minRequests", "100");
        System.setProperty("bench.runs", "1");

        BenchHarness.Result passing = BenchHarness.run(CounterFixture.correct(),
                Map.of(Strategy.NONE, new NoLockAdapter(), Strategy.REENTRANT_LOCK, new ReentrantLockAdapter(false)),
                Map.of());
        assertNotNull(passing.scorecard());
        assertEquals(6, passing.scorecard().expected());

        System.setProperty("bench.out", dir.resolve("failing.json").toString());
        BenchHarness.Result failing = BenchHarness.run(CounterFixture.alwaysTrue(),
                Map.of(Strategy.NONE, new NoLockAdapter()), Map.of());
        assertTrue(!failing.gatesPassed());
        assertNull(failing.scorecard(), "grid must not run on a fixture that failed its gates");
    }
}
