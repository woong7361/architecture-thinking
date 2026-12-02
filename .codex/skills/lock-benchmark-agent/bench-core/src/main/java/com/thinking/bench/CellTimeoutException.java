package com.thinking.bench;

/** 한 칸의 실행 시간 상한을 넘긴 경우. 칸을 비우는 이유가 된다. */
public class CellTimeoutException extends RuntimeException {
    public CellTimeoutException(int completedRounds, int plannedRounds) {
        super("time limit reached after " + completedRounds + " of " + plannedRounds + " rounds");
    }
}
