package com.thinking.bench;

/** 획득 대기 시간 안에 락을 잡지 못해 요청을 포기한 경우. 실패 집합의 한 종류다. */
public class LockNotAcquiredException extends Exception {
    public LockNotAcquiredException(String message) {
        super(message);
    }
}
