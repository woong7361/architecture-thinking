package com.thinking.bench;

/** 재시도 예산을 다 쓰고도 성공하지 못한 경우. 낙관적 락 변형이 대상 예외를 이것으로 바꿔 던진다. */
public class RetryExhaustedException extends Exception {
    public RetryExhaustedException(String message, Throwable cause) {
        super(message, cause);
    }
}
