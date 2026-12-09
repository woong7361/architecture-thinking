package com.thinking.bench;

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

/**
 * 생성된 테스트 클래스가 부르는 진입점. 테스트는 픽스처와 어댑터 맵만 만들고 이 메서드를 부른다.
 * 측정과 판정 로직은 전부 여기와 라이브러리에 있으므로 모델이 만드는 코드에는 들어가지 않는다.
 *
 * 시스템 프로퍼티로 조정한다.
 *   bench.mode         gates | grid | both. 기본 both. both 는 게이트가 전부 통과할 때만 격자를 돈다
 *   bench.out          결과 JSON 경로. 기본 bench-out/&lt;mode&gt;-&lt;시각&gt;.json
 *   bench.contentions  쉼표로 구분한 경합 수. 기본 2,10,30
 *   bench.rates        쉼표로 구분한 충돌율. 기본 0,0.1,0.5,1.0
 *   bench.minRequests  칸마다 모을 최소 요청 수. 기본 1000
 *   bench.runs         반복 수. 기본 3
 *   bench.budgetMs     지연 예산. 기본 200
 */
public final class BenchHarness {

    public record Result(String mode, List<RedGates.GateResult> gates, GridRunner.Scorecard scorecard, Path written) {
        public boolean gatesPassed() {
            return gates.stream().allMatch(RedGates.GateResult::passed);
        }
    }

    private BenchHarness() {
    }

    public static <C> Result run(BenchmarkFixture<C> fixture, Map<Strategy, LockAdapter> adapters,
                                 Map<String, Object> environment) throws InterruptedException, IOException {
        String mode = System.getProperty("bench.mode", "both");
        GridConfig config = configFromSystemProperties();

        List<RedGates.GateResult> gates = List.of();
        if (!mode.equals("grid")) {
            gates = RedGates.all(fixture, config, expectedStrategies());
            for (RedGates.GateResult gate : gates) {
                System.out.printf("BENCH_GATE gate=%s status=%s detail=\"%s\"%n",
                        gate.gate(), gate.status(), gate.detail());
            }
        }
        boolean gatesPassed = gates.stream().allMatch(RedGates.GateResult::passed);

        GridRunner.Scorecard scorecard = null;
        if (mode.equals("grid") || (mode.equals("both") && gatesPassed)) {
            scorecard = new GridRunner(config, System.out).run(fixture, adapters, environment);
        } else if (mode.equals("both")) {
            System.out.println("BENCH_SKIP grid reason=\"gates did not pass\"");
        }

        Path out = outputPath(mode);
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("mode", mode);
        json.put("expected_strategies", expectedStrategies());
        json.put("config", configJson(config));
        json.put("gates", gates.stream().map(g -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("gate", g.gate());
            m.put("status", g.status());
            m.put("detail", g.detail());
            return m;
        }).toList());
        if (scorecard != null) {
            json.putAll(scorecard.toJson());
        }
        Files.createDirectories(out.toAbsolutePath().getParent());
        Files.writeString(out, Json.write(json), StandardCharsets.UTF_8);
        System.out.println("BENCH_OUT path=" + out.toAbsolutePath());
        return new Result(mode, gates, scorecard, out);
    }

    public static GridConfig configFromSystemProperties() {
        GridConfig config = GridConfig.defaults();
        String rates = System.getProperty("bench.rates");
        if (rates != null) {
            config = config.withArrivalRates(Arrays.stream(rates.split(",")).map(String::trim)
                    .map(Integer::valueOf).toList());
        }
        String groups = System.getProperty("bench.groups");
        if (groups != null) {
            config = config.withGroupSizes(Arrays.stream(groups.split(",")).map(String::trim)
                    .map(Integer::valueOf).toList());
        }
        String sendForMs = System.getProperty("bench.sendForMs");
        if (sendForMs != null) {
            config = config.withSendFor(java.time.Duration.ofMillis(Long.parseLong(sendForMs)));
        }
        String maxInFlight = System.getProperty("bench.maxInFlight");
        if (maxInFlight != null) {
            config = config.withMaxInFlight(Integer.parseInt(maxInFlight));
        }
        String runs = System.getProperty("bench.runs");
        if (runs != null) {
            config = config.withRuns(Integer.parseInt(runs));
        }
        String budget = System.getProperty("bench.budgetMs");
        if (budget != null) {
            config = config.withLatencyBudget(Duration.ofMillis(Long.parseLong(budget)));
        }
        return config;
    }

    /**
     * 대상에 코드가 있다고 하네스가 말한 전략. `bench.expect` 로 받는다.
     *
     * 픽스처가 아니라 하네스가 정하는 값이다. 픽스처가 스스로 "나는 이 전략을 지원한다"고 말하게 두면 지원하지
     * 않는다고 말하는 것이 언제나 통과하는 길이 된다.
     */
    public static List<Strategy> expectedStrategies() {
        String given = System.getProperty("bench.expect", "").trim();
        if (given.isEmpty()) {
            return List.of();
        }
        return Arrays.stream(given.split(",")).map(String::trim).filter(s -> !s.isEmpty())
                .map(Strategy::valueOf).toList();
    }

    private static Path outputPath(String mode) {
        String given = System.getProperty("bench.out");
        if (given != null && !given.isBlank()) {
            return Path.of(given);
        }
        String stamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss"));
        return Path.of("bench-out", mode + "-" + stamp + ".json");
    }

    private static Map<String, Object> configJson(GridConfig config) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("strategies", config.strategies());
        m.put("arrival_rates", config.arrivalRates());
        m.put("group_sizes", config.groupSizes());
        m.put("send_for_ms", config.sendFor().toMillis());
        m.put("max_in_flight", config.maxInFlight());
        m.put("keys_needed", config.keysNeeded());
        m.put("runs", config.runs());
        m.put("latency_budget_ms", config.latencyBudget().toMillis());
        m.put("immediate_threshold_ms", config.immediateThreshold().toNanos() / 1_000_000.0);
        m.put("spread_threshold_pct", config.spreadThresholdPct());
        return m;
    }
}
