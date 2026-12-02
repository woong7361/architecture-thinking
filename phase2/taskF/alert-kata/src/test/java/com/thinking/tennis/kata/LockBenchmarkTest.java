package com.thinking.tennis.kata;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.thinking.bench.CellResult;
import com.thinking.bench.GridConfig;
import com.thinking.bench.GridRunner;
import com.thinking.bench.Json;
import com.thinking.bench.KeyPlan;
import com.thinking.bench.LockAdapter;
import com.thinking.bench.RedGates;
import com.thinking.bench.Strategy;
import com.thinking.bench.adapter.NoLockAdapter;
import com.thinking.bench.adapter.RedisLockAdapter;
import com.thinking.bench.adapter.ReentrantLockAdapter;
import com.thinking.bench.adapter.SynchronizedAdapter;
import io.lettuce.core.RedisClient;
import io.lettuce.core.RedisURI;
import io.lettuce.core.api.StatefulRedisConnection;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;
import org.junit.jupiter.api.parallel.Execution;
import org.junit.jupiter.api.parallel.ExecutionMode;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.mysql.MySQLContainer;

/**
 * G-4 시험대. 손으로 쓴 픽스처에 다섯 전략을 붙여 격자를 돌리고 스코어카드를 evidence/bench/ 에 쓴다.
 *
 * 전체 격자는 수십 분이 걸리므로 시스템 프로퍼티로만 켠다.
 *
 *   mvn -B -ntp -Dbench=true -Dtest=LockBenchmarkTest test
 *   mvn -B -ntp -Dbench=true -Dbench.contentions=2 -Dbench.rates=1.0 -Dbench.minRequests=200 -Dbench.runs=1 -Dtest=LockBenchmarkTest test
 */
@SpringBootTest
@Testcontainers
@Execution(ExecutionMode.SAME_THREAD)
@EnabledIfSystemProperty(named = "bench", matches = "true")
class LockBenchmarkTest {
    private static final String MYSQL_IMAGE = "mysql:8.4.8";
    private static final String REDIS_IMAGE = "redis:7.4-alpine";
    private static final int PREPARED_USERS = 64;
    private static final Path EVIDENCE_DIR = Path.of("evidence", "bench");

    @Container
    static final MySQLContainer MYSQL = new MySQLContainer(MYSQL_IMAGE)
            .withDatabaseName("alert_bench_kata")
            .withUsername("kata")
            .withPassword(requiredPassword());

    @Container
    static final GenericContainer<?> REDIS = new GenericContainer<>(REDIS_IMAGE).withExposedPorts(6379);

    private static RedisClient redisClient;
    private static StatefulRedisConnection<String, String> redisConnection;

    @DynamicPropertySource
    static void databaseProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", MYSQL::getJdbcUrl);
        registry.add("spring.datasource.username", MYSQL::getUsername);
        registry.add("spring.datasource.password", MYSQL::getPassword);
        // 같은 행을 기다리는 요청은 대기 중에도 커넥션을 쥔다. 풀이 경합 수보다 작으면 충돌이 아니라 풀 고갈을 재게 된다.
        registry.add("spring.datasource.hikari.maximum-pool-size", () -> "40");
    }

    private static String requiredPassword() {
        String password = System.getenv("KATA_DB_PASSWORD");
        if (password == null || password.isBlank()) {
            throw new IllegalStateException("Set KATA_DB_PASSWORD to your chosen disposable test password");
        }
        return password;
    }

    @BeforeAll
    static void connectRedis() {
        redisClient = RedisClient.create(RedisURI.Builder.redis(REDIS.getHost(), REDIS.getMappedPort(6379)).build());
        redisConnection = redisClient.connect();
        assertEquals("PONG", redisConnection.sync().ping());
    }

    @AfterAll
    static void closeRedis() {
        if (redisConnection != null) {
            redisConnection.close();
        }
        if (redisClient != null) {
            redisClient.shutdown(Duration.ofSeconds(5), Duration.ofSeconds(5));
        }
    }

    @Autowired
    JdbcTemplate jdbc;
    @Autowired
    AlertService service;
    @Autowired
    PessimisticAlertService pessimistic;
    @Autowired
    OptimisticSubscriptionAttempt optimisticAttempt;

    @Test
    void gatesPassAndTheGridProducesAScorecard() throws Exception {
        GridConfig config = configFromSystemProperties();
        AlertKataFixture fixture = new AlertKataFixture(jdbc, service, pessimistic, optimisticAttempt, PREPARED_USERS);
        int maxContention = config.contentions().stream().mapToInt(Integer::intValue).max().orElse(2);
        assertTrue(KeyPlan.keyCount(KeyPlan.assign(maxContention, 0.0)) <= PREPARED_USERS,
                "reset must prepare a user row for every key the plan can use");

        // 1. 양쪽 빨간불과 순차 통과. 픽스처가 맞는지를 실행으로 가린다.
        List<RedGates.GateResult> gates = RedGates.all(fixture, config);
        gates.forEach(g -> System.out.printf("BENCH_GATE gate=%s status=%s detail=\"%s\"%n",
                g.gate(), g.status(), g.detail()));

        // 2. 격자. 전략 없음은 비교 기준 행이다.
        Map<Strategy, LockAdapter> adapters = Map.of(
                Strategy.NONE, new NoLockAdapter(),
                Strategy.SYNCHRONIZED, new SynchronizedAdapter(config.immediateThreshold()),
                Strategy.REENTRANT_LOCK, new ReentrantLockAdapter(false),
                Strategy.REDIS, new RedisLockAdapter(redisConnection.sync(), Duration.ofSeconds(3),
                        Duration.ofMillis(5), Duration.ofSeconds(5), "bench:alert:"));
        GridRunner.Scorecard scorecard = new GridRunner(config, System.out).run(fixture, adapters, environment());

        // 3. 기록을 먼저 남기고 나서 판정한다. 판정이 틀려도 표는 남아야 한다.
        Path written = write(scorecard, gates);
        System.out.println("BENCH_SCORECARD path=" + written.toAbsolutePath());

        for (RedGates.GateResult gate : gates) {
            assertEquals(RedGates.Status.PASS, gate.status(), gate.gate() + ": " + gate.detail());
        }
        assertTrue(scorecard.covered(), "every cell must be measured or empty with a reason");
        for (CellResult cell : scorecard.cells()) {
            boolean shouldBreak = cell.cell().strategy() == Strategy.NONE && cell.cell().conflictRate() > 0.0;
            if (!shouldBreak) {
                assertEquals(0, cell.violations(), cell.cell().id() + " must keep the invariant");
            }
        }

        // 4. F-3 재현. 충돌율 100%, 경합 2에서 비관적 락의 p50이 낙관적 락보다 작아야 한다.
        Optional<CellResult> pessimisticCell = find(scorecard, Strategy.PESSIMISTIC, 2, 1.0);
        Optional<CellResult> optimisticCell = find(scorecard, Strategy.OPTIMISTIC, 2, 1.0);
        if (pessimisticCell.isPresent() && optimisticCell.isPresent()) {
            double p = pessimisticCell.get().latency().get("p50");
            double o = optimisticCell.get().latency().get("p50");
            System.out.printf("BENCH_GOLDEN cell=c2/r1.0 pessimisticP50=%.3f optimisticP50=%.3f reproduced=%s%n",
                    p, o, p < o);
            assertTrue(p < o, "F-3 result not reproduced: pessimistic p50 " + p + " vs optimistic p50 " + o);
        }
    }

    private static GridConfig configFromSystemProperties() {
        GridConfig config = GridConfig.defaults();
        String contentions = System.getProperty("bench.contentions");
        if (contentions != null) {
            config = config.withContentions(Arrays.stream(contentions.split(",")).map(String::trim)
                    .map(Integer::valueOf).toList());
        }
        String rates = System.getProperty("bench.rates");
        if (rates != null) {
            config = config.withConflictRates(Arrays.stream(rates.split(",")).map(String::trim)
                    .map(Double::valueOf).toList());
        }
        String minRequests = System.getProperty("bench.minRequests");
        if (minRequests != null) {
            config = config.withMinRequests(Integer.parseInt(minRequests));
        }
        String runs = System.getProperty("bench.runs");
        if (runs != null) {
            config = config.withRuns(Integer.parseInt(runs));
        }
        return config;
    }

    private Map<String, Object> environment() {
        Map<String, Object> env = new LinkedHashMap<>();
        env.put("java", System.getProperty("java.version"));
        env.put("mysql_image", MYSQL_IMAGE);
        env.put("redis_image", REDIS_IMAGE);
        env.put("mysql_version", jdbc.queryForObject("SELECT VERSION()", String.class));
        env.put("isolation", jdbc.queryForObject("SELECT @@session.transaction_isolation", String.class));
        env.put("hikari_pool", 40);
        env.put("cpus", Runtime.getRuntime().availableProcessors());
        env.put("recorded_at", LocalDateTime.now().toString());
        return env;
    }

    private static Path write(GridRunner.Scorecard scorecard, List<RedGates.GateResult> gates) throws IOException {
        Files.createDirectories(EVIDENCE_DIR);
        String stamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss"));
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("gates", gates.stream().map(g -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("gate", g.gate());
            m.put("status", g.status());
            m.put("detail", g.detail());
            return m;
        }).toList());
        json.putAll(scorecard.toJson());
        Path path = EVIDENCE_DIR.resolve("scorecard-" + stamp + ".json");
        Files.writeString(path, Json.write(json), StandardCharsets.UTF_8);
        return path;
    }

    private static Optional<CellResult> find(GridRunner.Scorecard scorecard, Strategy strategy, int contention,
                                             double rate) {
        return scorecard.cells().stream()
                .filter(c -> c.cell().strategy() == strategy && c.cell().contention() == contention
                        && c.cell().conflictRate() == rate)
                .findFirst();
    }
}
