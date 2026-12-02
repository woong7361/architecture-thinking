package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

/** 선언만으로 적은 변형이 재시도와 충돌 셈과 결과 조립을 라이브러리에게 맡기는지 본다. */
class VariantsTest {
    private static final class Conflict extends RuntimeException {
    }

    @Test
    void aCallThatSucceedsAtOnceIsImmediateWithNoConflicts() throws Exception {
        Entry entry = Variants.invoke(VariantSpec.once(request -> {}), "x");
        assertTrue(entry.immediate());
        assertEquals(0, entry.conflicts());
        assertEquals(0L, entry.waitNanos());
    }

    @Test
    void conflictsAreCountedAndBurntTimeBecomesTheWait() throws Exception {
        AtomicInteger calls = new AtomicInteger();
        VariantSpec<String> spec = VariantSpec.retrying(request -> {
            if (calls.incrementAndGet() < 3) {
                long until = System.nanoTime() + 200_000L;
                while (System.nanoTime() < until) {
                    Thread.onSpinWait();
                }
                throw new Conflict();
            }
        }, Conflict.class, 5);

        Entry entry = Variants.invoke(spec, "x");

        assertEquals(3, calls.get());
        assertEquals(2, entry.conflicts());
        assertTrue(!entry.immediate());
        assertTrue(entry.waitNanos() >= 400_000L, "두 번 버린 시간이 대기여야 한다: " + entry.waitNanos());
    }

    @Test
    void exhaustingTheRetriesBecomesRetryExhausted() {
        VariantSpec<String> spec = VariantSpec.retrying(request -> {
            throw new Conflict();
        }, Conflict.class, 3);
        RetryExhaustedException thrown = assertThrows(RetryExhaustedException.class,
                () -> Variants.invoke(spec, "x"));
        assertTrue(thrown.getMessage().contains("3 attempts"), thrown.getMessage());
        assertSame(Conflict.class, thrown.getCause().getClass());
    }

    @Test
    void anUndeclaredExceptionIsPassedThroughRatherThanCountedAsAConflict() {
        VariantSpec<String> spec = VariantSpec.retrying(request -> {
            throw new IllegalStateException("boom");
        }, Conflict.class, 3);
        IllegalStateException thrown = assertThrows(IllegalStateException.class,
                () -> Variants.invoke(spec, "x"));
        assertEquals("boom", thrown.getMessage());
    }

    @Test
    void retryingWithoutDeclaringTheConflictIsRejectedAtConstruction() {
        assertThrows(IllegalArgumentException.class, () -> new VariantSpec<String>(request -> {}, null, 3));
        assertThrows(IllegalArgumentException.class, () -> new VariantSpec<String>(null, null, 1));
        assertThrows(IllegalArgumentException.class, () -> new VariantSpec<String>(request -> {}, null, 0));
    }
}
