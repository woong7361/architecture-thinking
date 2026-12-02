package com.thinking.bench;

/** 임계 구역을 밖에서 감싸는 전략. 픽스처의 key로 잠그고 invoke를 감싼다. */
public interface LockAdapter {

    Entry around(Object key, ThrowingRunnable work) throws Exception;

    /** 대기를 보고할 수 있는가. 보고하지 못하면 스코어카드의 대기 칸을 비운다. */
    default boolean reportsWait() {
        return true;
    }
}
