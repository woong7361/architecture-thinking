package com.thinking.bench;

/** 스코어카드의 칸 하나. 전략 하나와 조건 하나의 교차점이다. */
public record Cell(Strategy strategy, int contention, double conflictRate) {
    public String id() {
        return strategy + "/c" + contention + "/r" + conflictRate;
    }
}
