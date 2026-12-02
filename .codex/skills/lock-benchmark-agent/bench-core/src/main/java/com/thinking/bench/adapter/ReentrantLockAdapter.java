package com.thinking.bench.adapter;

import com.thinking.bench.Entry;
import com.thinking.bench.LockAdapter;
import com.thinking.bench.ThrowingRunnable;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.locks.ReentrantLock;

/** 키별 ReentrantLock으로 감싼다. tryLock이 실패하면 기다린 것이고, 그 뒤 lock으로 들어간다. */
public final class ReentrantLockAdapter implements LockAdapter {
    private final ConcurrentHashMap<Object, ReentrantLock> locks = new ConcurrentHashMap<>();
    private final boolean fair;

    public ReentrantLockAdapter(boolean fair) {
        this.fair = fair;
    }

    @Override
    public Entry around(Object key, ThrowingRunnable work) throws Exception {
        ReentrantLock lock = locks.computeIfAbsent(key, k -> new ReentrantLock(fair));
        long before = System.nanoTime();
        boolean immediate = lock.tryLock();
        if (!immediate) {
            lock.lock();
        }
        long waited = System.nanoTime() - before;
        try {
            work.run();
            return new Entry(immediate, immediate ? 0 : 1, waited);
        } finally {
            lock.unlock();
        }
    }
}
