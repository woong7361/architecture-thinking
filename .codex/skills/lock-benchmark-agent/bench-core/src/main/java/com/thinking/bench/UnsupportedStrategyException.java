package com.thinking.bench;

/** 픽스처가 그 전략의 변형을 제공하지 않거나 어댑터가 없는 경우. 칸을 비우는 이유가 된다. */
public class UnsupportedStrategyException extends RuntimeException {
    public UnsupportedStrategyException(String message) {
        super(message);
    }
}
