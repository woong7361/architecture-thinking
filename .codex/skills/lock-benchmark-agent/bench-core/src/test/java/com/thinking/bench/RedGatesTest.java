package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * 게이트의 양방향 리허설. 맞는 픽스처는 통과하고, 결함을 하나씩 넣은 픽스처는 그 결함을 보는 게이트에서만 탈락해야 한다.
 */
class RedGatesTest {
    private static final GridConfig CONFIG = GridConfig.defaults()
            .withContentions(List.of(2, 8))
            .withMinRequests(200)
            .withRuns(1);

    @Test
    void correctFixturePassesAllThreeGates() {
        List<RedGates.GateResult> results = RedGates.all(CounterFixture.correct(), CONFIG);
        for (RedGates.GateResult result : results) {
            assertEquals(RedGates.Status.PASS, result.status(), result.gate() + ": " + result.detail());
        }
    }

    @Test
    void invariantThatIsAlwaysTrueFailsOnlyTheFullConflictGate() {
        CounterFixture fixture = CounterFixture.alwaysTrue();
        assertEquals(RedGates.Status.FAIL, RedGates.breaksAtFullConflict(fixture, 8, CONFIG).status());
        assertEquals(RedGates.Status.PASS, RedGates.holdsAtZeroConflict(fixture, 8, CONFIG).status());
        assertEquals(RedGates.Status.PASS, RedGates.sequential(fixture, 8).status());
    }

    @Test
    void fixtureThatIgnoresItsOwnKeyFailsOnlyTheZeroConflictGate() {
        CounterFixture fixture = CounterFixture.ignoringKey();
        assertEquals(RedGates.Status.PASS, RedGates.breaksAtFullConflict(fixture, 8, CONFIG).status());
        RedGates.GateResult zero = RedGates.holdsAtZeroConflict(fixture, 8, CONFIG);
        assertEquals(RedGates.Status.FAIL, zero.status(), zero.detail());
        assertEquals(RedGates.Status.PASS, RedGates.sequential(fixture, 8).status());
    }

    @Test
    void resetThatPreparesTooFewKeysFailsOnlyTheSequentialGate() {
        CounterFixture fixture = CounterFixture.preparing(3);
        RedGates.GateResult sequential = RedGates.sequential(fixture, 8);
        assertEquals(RedGates.Status.FAIL, sequential.status());
        assertTrue(sequential.detail().contains("keyIndex 3"), sequential.detail());
        assertEquals(RedGates.Status.PASS, RedGates.breaksAtFullConflict(fixture, 2, CONFIG).status());
    }
}
