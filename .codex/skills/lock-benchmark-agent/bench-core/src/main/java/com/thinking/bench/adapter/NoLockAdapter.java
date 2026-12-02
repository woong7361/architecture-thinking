package com.thinking.bench.adapter;

import com.thinking.bench.Entry;
import com.thinking.bench.LockAdapter;
import com.thinking.bench.ThrowingRunnable;

/** 전략 없음. 빨간불 게이트와 비교 기준 행에 쓴다. */
public final class NoLockAdapter implements LockAdapter {
    @Override
    public Entry around(Object key, ThrowingRunnable work) throws Exception {
        work.run();
        return Entry.IMMEDIATE;
    }

    @Override
    public boolean reportsWait() {
        return false;
    }
}
