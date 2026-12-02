package com.thinking.tennis.kata;

import com.thinking.bench.BenchmarkFixture;
import com.thinking.bench.Entry;
import com.thinking.bench.InvariantResult;
import com.thinking.bench.RetryExhaustedException;
import com.thinking.bench.Strategy;
import com.thinking.bench.VariantInvoker;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalLong;
import org.springframework.jdbc.core.JdbcTemplate;

/**
 * 알림 신청 임계 구역의 손으로 쓴 픽스처. 툴의 첫 시험대다.
 *
 * 명세:
 *   대상     AlertService.subscribe. 기존 신청을 조회하고 없으면 저장한다
 *   자원     alert_subscriptions 에서 (user_id, court_id, play_date, time_slot, status=WATCHING)인 행 집합
 *   락 키    user_id + court_id + play_date + time_slot
 *   불변식   같은 (user_id, court_id, play_date, time_slot)의 WATCHING 행은 회차 종료 시 1개
 *   keyIndex 사용자 ID를 바꾼다. 코트·날짜·시간대는 고정이므로 사용자가 다르면 키가 다르고 자원도 다르다
 *
 * 비관적 락과 낙관적 락은 데이터 접근 코드가 다른 변형이므로 variant 로 제공한다. 낙관적 락의 재시도는
 * F-3 과 같은 조건인 대기 없는 재시도 5회로 두어 그 결과가 재현되는지 볼 수 있게 했다.
 */
final class AlertKataFixture implements BenchmarkFixture<SubscribeCommand> {
    static final LocalDate PLAY_DATE = LocalDate.of(2026, 10, 10);
    static final long COURT = 10;
    static final String SLOT = "09:00-10:00";
    private static final int OPTIMISTIC_MAX_ATTEMPTS = 5;

    private final JdbcTemplate jdbc;
    private final AlertService service;
    private final PessimisticAlertService pessimistic;
    private final OptimisticSubscriptionAttempt optimisticAttempt;
    private final int preparedUsers;

    AlertKataFixture(JdbcTemplate jdbc, AlertService service, PessimisticAlertService pessimistic,
                     OptimisticSubscriptionAttempt optimisticAttempt, int preparedUsers) {
        this.jdbc = jdbc;
        this.service = service;
        this.pessimistic = pessimistic;
        this.optimisticAttempt = optimisticAttempt;
        this.preparedUsers = preparedUsers;
    }

    @Override
    public SubscribeCommand request(int keyIndex, int seq) {
        return new SubscribeCommand(keyIndex + 1, COURT, PLAY_DATE, SLOT);
    }

    @Override
    public Object key(SubscribeCommand request) {
        return request.userId() + ":" + request.courtId() + ":" + request.playDate() + ":" + request.timeSlot();
    }

    @Override
    public void invoke(SubscribeCommand request) {
        service.subscribe(request);
    }

    @Override
    public InvariantResult check() {
        List<Map<String, Object>> duplicates = jdbc.queryForList("""
                SELECT user_id, court_id, play_date, time_slot, COUNT(*) AS c
                FROM alert_subscriptions
                WHERE status = 'WATCHING'
                GROUP BY user_id, court_id, play_date, time_slot
                HAVING COUNT(*) > 1
                """);
        int violations = 0;
        String detail = "";
        for (Map<String, Object> row : duplicates) {
            int count = ((Number) row.get("c")).intValue();
            violations += count - 1;
            if (detail.isEmpty()) {
                detail = "user " + row.get("user_id") + " has " + count + " WATCHING rows";
            }
        }
        return new InvariantResult(violations, detail);
    }

    @Override
    public void reset() {
        jdbc.update("DELETE FROM alert_subscriptions");
        jdbc.update("DELETE FROM kata_users");
        StringBuilder values = new StringBuilder();
        for (int user = 1; user <= preparedUsers; user++) {
            if (user > 1) {
                values.append(", ");
            }
            values.append('(').append(user).append(", 0)");
        }
        jdbc.update("INSERT INTO kata_users (id, version) VALUES " + values);
    }

    @Override
    public Optional<VariantInvoker<SubscribeCommand>> variant(Strategy strategy) {
        return switch (strategy) {
            case PESSIMISTIC -> Optional.of(request -> {
                pessimistic.subscribe(request);
                // 대기가 DB 안에 있어 여기서는 보이지 않는다. 충돌은 rowLockWaits 로 센다.
                return Entry.IMMEDIATE;
            });
            case OPTIMISTIC -> Optional.of(this::subscribeOptimistically);
            default -> Optional.empty();
        };
    }

    private Entry subscribeOptimistically(SubscribeCommand request) throws RetryExhaustedException {
        int conflicts = 0;
        long waitNanos = 0;
        for (int attempt = 1; attempt <= OPTIMISTIC_MAX_ATTEMPTS; attempt++) {
            long started = System.nanoTime();
            try {
                optimisticAttempt.subscribe(request);
                return new Entry(conflicts == 0, conflicts, waitNanos);
            } catch (OptimisticConflictException conflict) {
                conflicts++;
                waitNanos += System.nanoTime() - started;
                if (attempt == OPTIMISTIC_MAX_ATTEMPTS) {
                    throw new RetryExhaustedException("optimistic retries exhausted after " + attempt, conflict);
                }
            }
        }
        throw new IllegalStateException("unreachable");
    }

    @Override
    public OptionalLong rowLockWaits() {
        Map<String, Object> row = jdbc.queryForMap("SHOW GLOBAL STATUS LIKE 'Innodb_row_lock_waits'");
        return OptionalLong.of(Long.parseLong(String.valueOf(row.get("Value"))));
    }
}
