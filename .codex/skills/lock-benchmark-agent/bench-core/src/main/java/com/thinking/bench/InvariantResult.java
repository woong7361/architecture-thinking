package com.thinking.bench;

/** 회차가 끝난 뒤 불변식을 확인한 결과. 위반 건수가 0이면 지켜진 것이다. */
public record InvariantResult(int violations, String detail) {
    public static InvariantResult ok() {
        return new InvariantResult(0, "");
    }

    public boolean holds() {
        return violations == 0;
    }
}
