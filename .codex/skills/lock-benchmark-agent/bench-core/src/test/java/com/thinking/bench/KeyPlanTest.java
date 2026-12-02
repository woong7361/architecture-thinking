package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class KeyPlanTest {
    @Test
    void halfOfTheRequestsShareKeyZeroAndTheRestAreDistinct() {
        assertArrayEquals(new int[] {0, 0, 0, 0, 0, 1, 2, 3, 4, 5}, KeyPlan.assign(10, 0.5));
        assertEquals(0.5, KeyPlan.designedConflict(KeyPlan.assign(10, 0.5)));
        assertEquals(6, KeyPlan.keyCount(KeyPlan.assign(10, 0.5)));
    }

    @Test
    void zeroConflictGivesEveryRequestItsOwnKey() {
        assertArrayEquals(new int[] {0, 1, 2, 3}, KeyPlan.assign(4, 0.0));
        assertEquals(0.0, KeyPlan.designedConflict(KeyPlan.assign(4, 0.0)));
    }

    @Test
    void fullConflictPutsEveryRequestOnKeyZero() {
        assertArrayEquals(new int[] {0, 0, 0}, KeyPlan.assign(3, 1.0));
        assertEquals(1.0, KeyPlan.designedConflict(KeyPlan.assign(3, 1.0)));
    }

    @Test
    void aSingleSharerIsNotAConflict() {
        // 10건의 10%는 1건이고, 혼자 쓰는 키는 충돌할 상대가 없다.
        assertArrayEquals(new int[] {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}, KeyPlan.assign(10, 0.1));
        assertEquals(0.0, KeyPlan.designedConflict(KeyPlan.assign(10, 0.1)));
        // 30건의 10%는 3건이라 충돌이 된다.
        assertEquals(0.1, KeyPlan.designedConflict(KeyPlan.assign(30, 0.1)), 1e-9);
    }
}
