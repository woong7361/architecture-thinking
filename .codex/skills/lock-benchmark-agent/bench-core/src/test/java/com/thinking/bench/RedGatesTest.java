package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;

/**
 * 점검의 양방향 리허설. 맞는 픽스처는 통과하고, 결함을 하나씩 넣은 픽스처는 그 결함을 보는 점검에서만 탈락해야 한다.
 *
 * 점검은 요청을 한꺼번에 놓으므로 초당 요청 수와 무관하다. 자리에 몰리는 요청 수만 쓴다.
 */
class RedGatesTest {
    // 초당 100건을 80밀리초 보내면 8건이고, CounterFixture 가 준비하는 자리 수와 같다.
    private static final GridConfig CONFIG = GridConfig.defaults()
            .withArrivalRates(List.of(100))
            .withGroupSizes(List.of(1, 8))
            .withSendFor(Duration.ofMillis(80))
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
        assertTrue(variant.detail().contains("변형을 제공하지 않는다"), variant.detail());
        for (RedGates.GateResult result : results.subList(0, results.size() - 1)) {
            assertEquals(RedGates.Status.PASS, result.status(), result.gate() + ": " + result.detail());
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
    void invariantThatIsAlwaysTrueFailsOnlyTheCrowdingGate() {
        CounterFixture fixture = CounterFixture.alwaysTrue();
        assertEquals(RedGates.Status.FAIL, RedGates.breaksUnderCrowding(fixture, CONFIG).status());
        assertEquals(RedGates.Status.PASS, RedGates.holdsWhenSpread(fixture, CONFIG).status());
        assertEquals(RedGates.Status.PASS, RedGates.sequential(fixture, 8).status());
    }

    @Test
    void fixtureThatIgnoresItsOwnKeyFailsOnlyTheSpreadGate() {
        CounterFixture fixture = CounterFixture.ignoringKey();
        assertEquals(RedGates.Status.PASS, RedGates.breaksUnderCrowding(fixture, CONFIG).status());
        RedGates.GateResult spread = RedGates.holdsWhenSpread(fixture, CONFIG);
        assertEquals(RedGates.Status.FAIL, spread.status(), spread.detail());
        assertEquals(RedGates.Status.PASS, RedGates.sequential(fixture, 8).status());
    }

    @Test
    void resetThatPreparesTooFewKeysFailsOnlyTheSequentialGate() {
        CounterFixture fixture = CounterFixture.preparing(3);
        RedGates.GateResult sequential = RedGates.sequential(fixture, 8);
        assertEquals(RedGates.Status.FAIL, sequential.status());
        assertTrue(sequential.detail().contains("place 3"), sequential.detail());
        assertEquals(RedGates.Status.PASS, RedGates.breaksUnderCrowding(fixture, CONFIG).status());
    }
}
