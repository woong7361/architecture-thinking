package com.thinking.bench;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/**
 * 한 칸을 한 번 실행한다. 회차마다 reset하고, 요청 N건을 같은 출발 신호로 보내고, 끝나면 불변식을 확인한다.
 * 지표는 전부 이 클래스가 어댑터를 부르는 자리, 즉 호출자 경계에서 잰다.
 */
public final class CellRunner {
    private final GridConfig config;

    public CellRunner(GridConfig config) {
        this.config = config;
    }

    public <C> CellSample run(BenchmarkFixture<C> fixture, Cell cell, LockAdapter adapter)
            throws InterruptedException {
        int contention = cell.contention();
        int rounds = config.roundsFor(contention);
        Optional<VariantSpec<C>> variant = cell.strategy().kind() == Strategy.Kind.VARIANT
                ? fixture.variant(cell.strategy())
                : Optional.empty();
        if (cell.strategy().kind() == Strategy.Kind.VARIANT && variant.isEmpty()) {
            throw new UnsupportedStrategyException(EmptyReason.ABSENT_IN_TARGET,
                    "fixture provides no variant for " + cell.strategy());
        }
        if (cell.strategy().kind() == Strategy.Kind.EXTERNAL && adapter == null) {
            throw new UnsupportedStrategyException(EmptyReason.NO_ADAPTER,
                    "no adapter registered for " + cell.strategy());
        }

        ExecutorService pool = Executors.newFixedThreadPool(contention);
        List<Outcome> outcomes = new ArrayList<>(rounds * contention);
        List<Double> roundMillis = new ArrayList<>(rounds);
        int violations = 0;
        String violationDetail = "";
        long rowLockWaits = 0;
        long deadline = System.nanoTime() + config.cellTimeLimit().toNanos();
        try {
            for (int round = 0; round < rounds; round++) {
                if (System.nanoTime() > deadline) {
                    throw new CellTimeoutException(round, rounds);
                }
                fixture.reset();
                int[] plan = KeyPlan.assign(contention, cell.conflictRate());
                List<C> requests = new ArrayList<>(contention);
                for (int i = 0; i < contention; i++) {
                    requests.add(fixture.request(plan[i], i));
                }
                long waitsBefore = fixture.rowLockWaits().orElse(0L);

                CountDownLatch ready = new CountDownLatch(contention);
                CountDownLatch start = new CountDownLatch(1);
                List<Future<Outcome>> futures = new ArrayList<>(contention);
                for (C request : requests) {
                    futures.add(pool.submit(() -> {
                        ready.countDown();
                        start.await();
                        return execute(fixture, variant, adapter, request);
                    }));
                }
                ready.await();
                long roundStart = System.nanoTime();
                start.countDown();
                for (Future<Outcome> future : futures) {
                    outcomes.add(await(future));
                }
                roundMillis.add((System.nanoTime() - roundStart) / 1_000_000.0);

                rowLockWaits += fixture.rowLockWaits().orElse(0L) - waitsBefore;
                InvariantResult invariant = fixture.check();
                if (!invariant.holds()) {
                    violations += invariant.violations();
                    if (violationDetail.isEmpty()) {
                        violationDetail = invariant.detail();
                    }
                }
            }
        } finally {
            pool.shutdownNow();
        }
        return new CellSample(cell, rounds, outcomes, violations, violationDetail, roundMillis, rowLockWaits);
    }

    private static <C> Outcome execute(BenchmarkFixture<C> fixture, Optional<VariantSpec<C>> variant,
                                       LockAdapter adapter, C request) {
        long start = System.nanoTime();
        try {
            Entry entry = variant.isPresent()
                    ? Variants.invoke(variant.get(), request)
                    : adapter.around(fixture.key(request), () -> fixture.invoke(request));
            return new Outcome(Outcome.Kind.OK, start, System.nanoTime(), entry.immediate(), entry.conflicts(),
                    entry.waitNanos(), null);
        } catch (LockNotAcquiredException e) {
            return new Outcome(Outcome.Kind.NOT_ACQUIRED, start, System.nanoTime(), false, 1,
                    System.nanoTime() - start, e.getMessage());
        } catch (RetryExhaustedException e) {
            return new Outcome(Outcome.Kind.EXHAUSTED, start, System.nanoTime(), false, 1,
                    System.nanoTime() - start, e.getMessage());
        } catch (Exception e) {
            return new Outcome(Outcome.Kind.EXCEPTION, start, System.nanoTime(), false, 0, 0L,
                    e.getClass().getSimpleName());
        }
    }

    private static Outcome await(Future<Outcome> future) throws InterruptedException {
        try {
            return future.get();
        } catch (ExecutionException e) {
            throw new IllegalStateException("worker failed outside the measured call", e.getCause());
        }
    }
}
