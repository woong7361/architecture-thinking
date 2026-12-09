package com.thinking.bench;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class KeyPlanTest {
    @Test
    void requestsAdvanceToTheNextPlaceAfterTheGroupIsFull() {
        int[] places = new int[8];
        for (int i = 0; i < places.length; i++) {
            places[i] = KeyPlan.keyFor(i, 3);
        }
        assertEquals(0, places[0]);
        assertEquals(0, places[2]);
        assertEquals(1, places[3]);
        assertEquals(1, places[5]);
        assertEquals(2, places[6]);
    }

    @Test
    void oneRequestPerPlaceGivesEveryRequestItsOwnPlace() {
        for (int i = 0; i < 5; i++) {
            assertEquals(i, KeyPlan.keyFor(i, 1));
        }
        assertEquals(5, KeyPlan.keyCount(5, 1));
    }

    @Test
    void everyRequestOnOnePlaceWhenTheGroupHoldsThemAll() {
        for (int i = 0; i < 30; i++) {
            assertEquals(0, KeyPlan.keyFor(i, 30));
        }
        assertEquals(1, KeyPlan.keyCount(30, 30));
    }

    @Test
    void theLastPlaceCountsEvenWhenItIsNotFull() {
        // 요청 10건을 3건씩 나누면 자리 넷이고 마지막 자리에는 1건만 든다.
        assertEquals(4, KeyPlan.keyCount(10, 3));
        assertEquals(3, KeyPlan.keyFor(9, 3));
    }

    @Test
    void aGroupSizeBelowOneIsTreatedAsOne() {
        assertEquals(7, KeyPlan.keyFor(7, 0));
        assertEquals(10, KeyPlan.keyCount(10, 0));
    }
}
