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
        List<RedGates.GateResult> results = RedGates.all(CounterFixture.correct(), CONFIG, List.of());
        assertEquals(3, results.size());
        for (RedGates.GateResult result : results) {
            assertEquals(RedGates.Status.PASS, result.status(), result.gate() + ": " + result.detail());
        }
    }

    @Test
    void aFixtureThatProvidesAWorkingVariantPassesTheVariantGate() {
        List<RedGates.GateResult> results =
                RedGates.all(CounterFixture.withVariant(), CONFIG, List.of(Strategy.PESSIMISTIC));
        assertEquals(4, results.size());
        for (RedGates.GateResult result : results) {
            assertEquals(RedGates.Status.PASS, result.status(), result.gate() + ": " + result.detail());
        }
    }

    @Test
    void aMissingVariantFailsOnlyTheVariantGate() {
        List<RedGates.GateResult> results =
                RedGates.all(CounterFixture.correct(), CONFIG, List.of(Strategy.PESSIMISTIC));
        RedGates.GateResult variant = results.get(results.size() - 1);
        assertEquals("variant", variant.gate());
        assertEquals(RedGates.Status.FAIL, variant.status());
        assertTrue(variant.detail().contains("제공하지 않는다"), variant.detail());
        for (RedGates.GateResult other : results.subList(0, 3)) {
            assertEquals(RedGates.Status.PASS, other.status(), other.gate() + ": " + other.detail());
        }
    }

    @Test
    void aVariantThatBreaksTheInvariantFailsTheVariantGate() {
        RedGates.GateResult result =
                RedGates.variant(CounterFixture.withBrokenVariant(), Strategy.PESSIMISTIC, CONFIG);
        assertEquals(RedGates.Status.FAIL, result.status(), result.detail());
        assertTrue(result.detail().contains("불변식을 어겼다"), result.detail());
    }

    @Test
    void aStrategyThatIsNotAVariantIsUnmeasuredRatherThanFailed() {
        RedGates.GateResult result =
                RedGates.variant(CounterFixture.withVariant(), Strategy.REDIS, CONFIG);
        assertEquals(RedGates.Status.UNMEASURED, result.status(), result.detail());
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
