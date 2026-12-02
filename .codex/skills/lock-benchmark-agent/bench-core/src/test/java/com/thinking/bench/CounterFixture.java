package com.thinking.bench;

import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 리허설용 픽스처. 키별 카운터를 읽고 잠깐 멈춘 뒤 1을 더해 쓴다. 락이 없으면 같은 키에서 갱신이 유실된다.
 * 불변식은 "키마다 카운터가 그 키로 들어온 요청 수와 같다"이다.
 *
 * 결함을 하나씩 일부러 넣을 수 있어 게이트가 그것을 잡는지 확인하는 데 쓴다.
 */
final class CounterFixture implements BenchmarkFixture<CounterFixture.Request> {
    record Request(int keyIndex, int seq) {
    }

    private final Map<Integer, Integer> counters = new ConcurrentHashMap<>();
    private final Map<Integer, Integer> expected = new ConcurrentHashMap<>();
    /** 변형을 어떻게 제공하는가. 변형 게이트의 양방향 리허설에 쓴다. */
    enum VariantMode { NONE, SAFE, BROKEN }

    private final boolean ignoreKey;
    private final boolean invariantAlwaysTrue;
    private final int preparedKeys;
    private final long workNanos;
    private final VariantMode variantMode;
    private final Map<Integer, java.util.concurrent.locks.ReentrantLock> variantLocks = new ConcurrentHashMap<>();

    static CounterFixture correct() {
        return new CounterFixture(false, false, 64, 300_000L, VariantMode.NONE);
    }

    /** 변형을 제공하고 그 안에서 키별 락으로 감싸 불변식을 지킨다. */
    static CounterFixture withVariant() {
        return new CounterFixture(false, false, 64, 300_000L, VariantMode.SAFE);
    }

    /** 변형을 제공하지만 감싸지 않아 불변식을 깨뜨린다. 변형 게이트가 잡아야 한다. */
    static CounterFixture withBrokenVariant() {
        return new CounterFixture(false, false, 64, 300_000L, VariantMode.BROKEN);
    }

    /** key()는 keyIndex를 돌려주지만 invoke는 전부 0번 카운터를 건드린다. 0% 빨간불이 잡아야 한다. */
    static CounterFixture ignoringKey() {
        return new CounterFixture(true, false, 64, 300_000L, VariantMode.NONE);
    }

    /** 불변식이 항상 참이다. 100% 빨간불이 잡아야 한다. */
    static CounterFixture alwaysTrue() {
        return new CounterFixture(false, true, 64, 300_000L, VariantMode.NONE);
    }

    /** reset이 키 셋만 준비한다. 순차 통과 게이트가 잡아야 한다. */
    static CounterFixture preparing(int keys) {
        return new CounterFixture(false, false, keys, 300_000L, VariantMode.NONE);
    }

    private CounterFixture(boolean ignoreKey, boolean invariantAlwaysTrue, int preparedKeys, long workNanos,
                           VariantMode variantMode) {
        this.ignoreKey = ignoreKey;
        this.invariantAlwaysTrue = invariantAlwaysTrue;
        this.preparedKeys = preparedKeys;
        this.workNanos = workNanos;
        this.variantMode = variantMode;
    }

    @Override
    public Optional<VariantInvoker<Request>> variant(Strategy strategy) {
        if (variantMode == VariantMode.NONE || strategy != Strategy.PESSIMISTIC) {
            return Optional.empty();
        }
        if (variantMode == VariantMode.BROKEN) {
            return Optional.of(request -> {
                invoke(request);
                return Entry.IMMEDIATE;
            });
        }
        return Optional.of(request -> {
            var lock = variantLocks.computeIfAbsent(request.keyIndex(),
                    k -> new java.util.concurrent.locks.ReentrantLock());
            long before = System.nanoTime();
            boolean immediate = lock.tryLock();
            if (!immediate) {
                lock.lock();
            }
            long waited = System.nanoTime() - before;
            try {
                invoke(request);
                return new Entry(immediate, immediate ? 0 : 1, waited);
            } finally {
                lock.unlock();
            }
        });
    }

    @Override
    public Request request(int keyIndex, int seq) {
        return new Request(keyIndex, seq);
    }

    @Override
    public Object key(Request request) {
        return request.keyIndex();
    }

    @Override
    public void invoke(Request request) {
        int k = ignoreKey ? 0 : request.keyIndex();
        Integer current = counters.get(k);
        if (current == null) {
            throw new IllegalStateException("key not prepared: " + k);
        }
        long until = System.nanoTime() + workNanos;
        while (System.nanoTime() < until) {
            Thread.onSpinWait();
        }
        counters.put(k, current + 1);
        expected.merge(k, 1, Integer::sum);
    }

    @Override
    public InvariantResult check() {
        if (invariantAlwaysTrue) {
            return InvariantResult.ok();
        }
        int lost = 0;
        StringBuilder detail = new StringBuilder();
        for (Map.Entry<Integer, Integer> e : expected.entrySet()) {
            int actual = counters.getOrDefault(e.getKey(), 0);
            if (actual != e.getValue()) {
                lost += e.getValue() - actual;
                if (detail.isEmpty()) {
                    detail.append("key ").append(e.getKey()).append(" expected ").append(e.getValue())
                            .append(" actual ").append(actual);
                }
            }
        }
        return new InvariantResult(lost, detail.toString());
    }

    @Override
    public void reset() {
        counters.clear();
        expected.clear();
        for (int k = 0; k < preparedKeys; k++) {
            counters.put(k, 0);
        }
    }
}
