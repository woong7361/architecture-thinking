package com.thinking.bench;

/** 요청 하나의 결과. 호출자 경계에서 잰 값만 들어 있다. */
public record Outcome(Kind kind, long startNanos, long endNanos, boolean immediate, int conflicts,
                      long waitNanos, String error) {

    /** 실패 집합은 전략과 무관하게 셋이다. 불변식 위반은 요청이 아니라 회차에 붙으므로 여기 없다. */
    public enum Kind { OK, NOT_ACQUIRED, EXHAUSTED, EXCEPTION }

    public double latencyMillis() {
        return (endNanos - startNanos) / 1_000_000.0;
    }

    public double waitMillis() {
        return waitNanos / 1_000_000.0;
    }

    public boolean success() {
        return kind == Kind.OK;
    }
}
