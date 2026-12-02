package com.thinking.bench;

/** 그 전략을 돌릴 수 없는 경우. 칸을 비우는 이유가 되고, 그 이유는 닫힌 목록에서 고른다. */
public class UnsupportedStrategyException extends RuntimeException {
    private final EmptyReason code;

    public UnsupportedStrategyException(EmptyReason code, String message) {
        super(message);
        this.code = code;
    }

    public EmptyReason code() {
        return code;
    }
}
