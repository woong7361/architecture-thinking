package com.thinking.bench.adapter;

import com.thinking.bench.Entry;
import com.thinking.bench.LockAdapter;
import com.thinking.bench.ThrowingRunnable;
import java.time.Duration;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 키별 모니터 객체로 감싼다. synchronized는 기다렸는지를 알려 주지 않으므로 진입 전후 시각 차이가
 * 임계값을 넘으면 기다린 것으로 센다. 임계값은 측정 노이즈보다 커야 한다.
 */
public final class SynchronizedAdapter implements LockAdapter {
    private final ConcurrentHashMap<Object, Object> monitors = new ConcurrentHashMap<>();
    private final long immediateThresholdNanos;

    public SynchronizedAdapter(Duration immediateThreshold) {
        this.immediateThresholdNanos = immediateThreshold.toNanos();
    }

    @Override
    public Entry around(Object key, ThrowingRunnable work) throws Exception {
        Object monitor = monitors.computeIfAbsent(key, k -> new Object());
        long before = System.nanoTime();
        synchronized (monitor) {
            long waited = System.nanoTime() - before;
            work.run();
            boolean immediate = waited < immediateThresholdNanos;
            return new Entry(immediate, immediate ? 0 : 1, waited);
        }
    }
}
