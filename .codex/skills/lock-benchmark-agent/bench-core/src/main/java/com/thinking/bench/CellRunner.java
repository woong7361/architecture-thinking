package com.thinking.bench;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.Semaphore;
import java.util.concurrent.locks.LockSupport;

/**
 * 한 조건을 한 번 실행한다. 정해진 속도로 요청을 보내고, 전부 끝난 뒤 불변식을 확인한다.
 * 지표는 전부 이 클래스가 어댑터를 부르는 자리, 즉 호출자 경계에서 잰다.
 *
 * 요청을 한꺼번에 놓지 않고 시계대로 보낸다. 한꺼번에 놓으면 그 수를 내가 정하게 되고, 초당 몇 건이 들어오는지는
 * 결과로만 나온다. 그러면 사용자 수를 손잡이로 쓸 수 없다. 시계대로 보내면 초당 요청 수가 입력이 되고 동시에
 * 떠 있는 요청 수가 결과가 된다.
 *
 * 동시에 떠 있는 요청 수에 상한을 둔다. 전략이 들어오는 속도를 못 따라가면 떠 있는 요청이 끝없이 늘어나기
 * 때문이다. 상한에 닿으면 보내는 쪽이 밀리고, 그 밀림이 "이 속도를 못 따라갔다"는 기록이 된다.
 */
public final class CellRunner {
    private final GridConfig config;

    public CellRunner(GridConfig config) {
        this.config = config;
    }

    public <C> CellSample run(BenchmarkFixture<C> fixture, Cell cell, LockAdapter adapter)
            throws InterruptedException {
        int total = config.plannedRequests(cell.arrivalRate());
        long interval = config.intervalNanos(cell.arrivalRate());
        requireRunnable(fixture, cell, adapter);
        Optional<VariantSpec<C>> variant = variantOf(fixture, cell);

        // 가상 스레드를 쓴다. 떠 있는 요청 수의 상한은 세마포어가 맡고, 스레드 수가 그 상한을 대신하면
        // 상한에 닿았는지를 보내는 쪽의 밀림으로 읽을 수 없다.
        ExecutorService pool = Executors.newVirtualThreadPerTaskExecutor();
        Semaphore inFlight = new Semaphore(config.maxInFlight());
        List<Future<Outcome>> futures = new ArrayList<>(total);
        List<Double> lag = new ArrayList<>(total);
        List<Outcome> outcomes = new ArrayList<>(total);
        try {
            fixture.reset();
            long waitsBefore = fixture.rowLockWaits().orElse(0L);
            long start = System.nanoTime();
            long deadline = start + config.cellTimeLimit().toNanos();

            boolean truncated = false;
            for (int i = 0; i < total; i++) {
                long due = start + i * interval;
                sleepUntil(due);
                inFlight.acquire();
                long sentAt = System.nanoTime();
                if (sentAt > deadline) {
                    // 상한에 닿았으면 보내기를 멈추고 여기까지를 기록한다. 던지면 이 조건이 비워지고,
                    // 그러면 "이 속도를 따라가지 못했다"는 가장 중요한 결과가 사라진다.
                    inFlight.release();
                    truncated = true;
                    break;
                }
                lag.add((sentAt - due) / 1_000_000.0);
                C request = fixture.request(KeyPlan.keyFor(i, cell.groupSize()), i);
                futures.add(pool.submit(() -> {
                    try {
                        return execute(fixture, variant, adapter, request);
                    } finally {
                        inFlight.release();
                    }
                }));
            }
            // 보내기를 멈춘 뒤 떠 있는 요청을 전부 기다린다. 기다리지 않고 끝내면 느린 요청이 집계에서 빠져
            // 지연 분포가 위에서 잘린다. 다만 상한을 둔다. 못 따라가는 전략은 기다림이 끝나지 않는다.
            int unfinished = 0;
            for (Future<Outcome> future : futures) {
                long left = deadline - System.nanoTime();
                Outcome outcome = left <= 0 ? null : awaitUntil(future, left);
                if (outcome == null) {
                    unfinished++;
                    future.cancel(true);
                } else {
                    outcomes.add(outcome);
                }
            }
            double elapsed = (System.nanoTime() - start) / 1_000_000.0;
            long waits = fixture.rowLockWaits().orElse(0L) - waitsBefore;
            InvariantResult invariant = fixture.check();
            return new CellSample(cell, outcomes, invariant.holds() ? 0 : invariant.violations(),
                    invariant.holds() ? "" : invariant.detail(), elapsed, lag, waits, total,
                    truncated || unfinished > 0, unfinished);
        } finally {
            pool.shutdownNow();
        }
    }

    /**
     * 요청 n건을 같은 출발 신호로 한꺼번에 놓는다. 자리는 groupSize 로 배정한다.
     *
     * 측정은 시계대로 보내지만 점검은 이 방식을 쓴다. 시계로는 경쟁을 강제할 수 없기 때문이다. 임계 구역이
     * 요청 간격보다 짧으면 앞 요청이 끝난 뒤에 다음 요청이 들어와 겹치지 않는다. 그 상태로 "락 없이 깨지는가"를
     * 물으면 픽스처가 맞는데도 탈락한다. 점검은 부하를 재는 것이 아니라 픽스처가 경쟁하는 자리를 잡았는지를
     * 보는 검사이므로 최악을 만들어야 한다.
     */
    public <C> CellSample burst(BenchmarkFixture<C> fixture, Cell cell, LockAdapter adapter, int requests)
            throws InterruptedException {
        requireRunnable(fixture, cell, adapter);
        Optional<VariantSpec<C>> variant = variantOf(fixture, cell);
        // 출발선은 요청 전부가 모여야 열린다. 스레드 수가 요청 수보다 적으면 남은 요청이 큐에서 기다리며
        // 출발선이 열리지 않는다. 가상 스레드는 요청마다 하나씩 주어도 되므로 그 교착이 생기지 않는다.
        ExecutorService pool = Executors.newVirtualThreadPerTaskExecutor();
        List<Outcome> outcomes = new ArrayList<>(requests);
        try {
            fixture.reset();
            long waitsBefore = fixture.rowLockWaits().orElse(0L);
            CountDownLatch ready = new CountDownLatch(requests);
            CountDownLatch go = new CountDownLatch(1);
            List<Future<Outcome>> futures = new ArrayList<>(requests);
            for (int i = 0; i < requests; i++) {
                C request = fixture.request(KeyPlan.keyFor(i, cell.groupSize()), i);
                futures.add(pool.submit(() -> {
                    ready.countDown();
                    go.await();
                    return execute(fixture, variant, adapter, request);
                }));
            }
            ready.await();
            long start = System.nanoTime();
            go.countDown();
            for (Future<Outcome> future : futures) {
                outcomes.add(await(future));
            }
            double elapsed = (System.nanoTime() - start) / 1_000_000.0;
            long waits = fixture.rowLockWaits().orElse(0L) - waitsBefore;
            InvariantResult invariant = fixture.check();
            return new CellSample(cell, outcomes, invariant.holds() ? 0 : invariant.violations(),
                    invariant.holds() ? "" : invariant.detail(), elapsed, List.of(0.0), waits,
                    requests, false, 0);
        } finally {
            pool.shutdownNow();
        }
    }

    private <C> void requireRunnable(BenchmarkFixture<C> fixture, Cell cell, LockAdapter adapter) {
        if (cell.strategy().kind() == Strategy.Kind.VARIANT && fixture.variant(cell.strategy()).isEmpty()) {
            throw new UnsupportedStrategyException(EmptyReason.ABSENT_IN_TARGET,
                    "fixture provides no variant for " + cell.strategy());
        }
        if (cell.strategy().kind() == Strategy.Kind.EXTERNAL && adapter == null) {
            throw new UnsupportedStrategyException(EmptyReason.NO_ADAPTER,
                    "no adapter registered for " + cell.strategy());
        }
    }

    private <C> Optional<VariantSpec<C>> variantOf(BenchmarkFixture<C> fixture, Cell cell) {
        return cell.strategy().kind() == Strategy.Kind.VARIANT ? fixture.variant(cell.strategy()) : Optional.empty();
    }

    /**
     * 그 시각까지 기다린다. 남은 시간이 길면 park 하고 마지막 구간만 돈다.
     *
     * 윈도우의 타이머 분해능이 밀리초 단위라서 park 만 쓰면 초당 1,000건 같은 속도에서 간격이 흔들린다.
     * 마지막 1밀리초를 돌면 흔들림이 줄고, 그 대가로 CPU 를 조금 쓴다.
     */
    private static void sleepUntil(long dueNanos) {
        long remaining = dueNanos - System.nanoTime();
        if (remaining > 2_000_000L) {
            LockSupport.parkNanos(remaining - 1_000_000L);
        }
        while (System.nanoTime() < dueNanos) {
            Thread.onSpinWait();
        }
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

    /** 그 시간만큼만 기다린다. 못 끝내면 null 을 돌려주고, 부른 쪽이 끝나지 못한 건수로 센다. */
    private static Outcome awaitUntil(Future<Outcome> future, long nanos) throws InterruptedException {
        try {
            return future.get(nanos, java.util.concurrent.TimeUnit.NANOSECONDS);
        } catch (java.util.concurrent.TimeoutException e) {
            return null;
        } catch (ExecutionException e) {
            throw new IllegalStateException("worker failed outside the measured call", e.getCause());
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
