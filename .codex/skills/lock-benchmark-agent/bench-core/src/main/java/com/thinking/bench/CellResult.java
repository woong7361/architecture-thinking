package com.thinking.bench;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * 한 조건을 여러 번 실행한 결과를 집계한 것. 통계마다 반복 사이 중앙값을 적고 산포를 따로 적는다.
 * 스코어카드의 조건 하나가 이 객체다.
 *
 * @param offeredRate  설정이 제시한 초당 요청 수
 * @param achievedRate 실제로 처리한 초당 요청 수. 요청 수를 걸린 시간으로 나눈 값이다
 * @param keptUp       제시한 속도를 따라갔는가. 못 따라가면 지연 분포만 보고는 느린 전략과 구별되지 않는다
 * @param attempts     요청 하나가 들어가기까지 즉시 진입에 실패한 횟수의 통계. 전략마다 다르다
 * @param insufficient 실행을 합쳐도 표본이 모자라 비운 백분위
 * @param pooled       실행마다 따로는 표본이 모자라, 실행을 합친 표본에서 구한 백분위. 합치면 중앙값이 아니라 한 값이다
 */
public record CellResult(Cell cell, int requests, int places, int runs, int violations, String violationDetail,
                         Map<String, Double> latency, long[] histogram, List<String> insufficient,
                         List<String> pooled,
                         Map<String, Double> spreadPct, List<String> spreadExceeded, Map<String, Double> waitMs,
                         double offeredRate, double achievedRate, boolean keptUp, boolean truncated,
                         int unfinished, Map<String, Double> sendLag,
                         double observedConflict, Map<String, Double> attempts,
                         double failureRate, Map<Outcome.Kind, Integer> failuresByKind) {

    /** 따라간 것으로 보는 하한. 제시한 속도의 이 비율을 넘어야 한다. */
    public static final double KEPT_UP_RATIO = 0.9;

    public boolean disqualified() {
        return violations > 0;
    }

    public static CellResult aggregate(List<CellSample> samples, GridConfig config, boolean reportsWait) {
        if (samples.isEmpty()) {
            throw new IllegalArgumentException("no samples");
        }
        Cell cell = samples.get(0).cell();
        List<LatencyStats> perRun = new ArrayList<>();
        List<Outcome> all = new ArrayList<>();
        List<Double> elapsed = new ArrayList<>();
        List<Double> lags = new ArrayList<>();
        int violations = 0;
        String detail = "";
        long rowLockWaits = 0;
        for (CellSample sample : samples) {
            List<Double> latencies = sample.outcomes().stream().map(Outcome::latencyMillis).toList();
            perRun.add(LatencyStats.of(latencies, config.latencyBudget()));
            all.addAll(sample.outcomes());
            elapsed.add(sample.elapsedMillis());
            lags.addAll(sample.sendLagMillis());
            violations += sample.violations();
            if (detail.isEmpty()) {
                detail = sample.violationDetail();
            }
            rowLockWaits += sample.rowLockWaits();
        }

        // 실행마다 따로 구한 백분위가 표본 부족이면 실행을 합친 표본에서 다시 구한다. 합친 값은 실행 사이
        // 중앙값이 아니므로 어느 이름이 그렇게 나왔는지 pooled 에 남긴다. 합쳐도 모자라면 비운 채 둔다.
        List<Double> allLatencies = all.stream().map(Outcome::latencyMillis).toList();
        LatencyStats pooledStats = LatencyStats.of(allLatencies, config.latencyBudget());
        Map<String, Double> latency = new LinkedHashMap<>();
        Map<String, Double> spread = new LinkedHashMap<>();
        List<String> exceeded = new ArrayList<>();
        List<String> insufficient = new ArrayList<>();
        List<String> pooled = new ArrayList<>();
        for (String name : LatencyStats.NAMES) {
            double[] values = perRun.stream().mapToDouble(s -> s.value(name)).toArray();
            double value = median(values);
            if (Double.isNaN(value) && perRun.get(0).insufficient().contains(name)) {
                if (pooledStats.insufficient().contains(name)) {
                    insufficient.add(name);
                } else {
                    value = pooledStats.value(name);
                    pooled.add(name);
                }
            }
            latency.put(name, value);
            // 최대값은 표본 하나라 실행마다 다른 것이 정상이다. 산포는 적되 표시는 붙이지 않는다.
            if (List.of("p50", "p95", "p99", "max").contains(name)) {
                double pct = spreadPct(values);
                spread.put(name, pct);
                if (!name.equals("max") && !Double.isNaN(pct) && pct > config.spreadThresholdPct()) {
                    exceeded.add(name);
                }
            }
        }
        if (pooled.contains("p99") && Double.isNaN(latency.get("tail_ratio"))) {
            latency.put("tail_ratio", pooledStats.tailRatio());  // p99 를 합쳐서 구했으면 그 비율도 같은 출처다
        }
        long[] histogram = new long[LatencyStats.EDGES_MS.length];
        for (LatencyStats stats : perRun) {
            for (int i = 0; i < histogram.length; i++) {
                histogram[i] += stats.histogram()[i];
            }
        }

        Map<String, Double> wait = new LinkedHashMap<>();
        if (reportsWait) {
            List<Double> waits = all.stream().map(Outcome::waitMillis).toList();
            LatencyStats waitStats = LatencyStats.of(waits, config.latencyBudget());
            double waitSum = waits.stream().mapToDouble(Double::doubleValue).sum();
            double latencySum = all.stream().mapToDouble(Outcome::latencyMillis).sum();
            wait.put("p50", waitStats.p50());
            wait.put("p95", waitStats.p95());
            wait.put("max", waitStats.max());
            wait.put("share", latencySum == 0 ? Double.NaN : waitSum / latencySum);
        }

        // 제시한 속도와 실제로 처리한 속도. 둘이 벌어지면 그 조건을 못 따라간 것이다.
        boolean truncated = samples.stream().anyMatch(CellSample::truncated);
        int unfinished = samples.stream().mapToInt(CellSample::unfinished).sum();
        double[] rates = samples.stream()
                .mapToDouble(s -> s.elapsedMillis() <= 0 ? Double.NaN
                        : s.outcomes().size() / s.elapsedMillis() * 1000.0)
                .toArray();
        double achieved = median(rates);
        double offered = cell.arrivalRate();
        boolean keptUp = !truncated && !Double.isNaN(achieved) && achieved >= offered * KEPT_UP_RATIO;

        LatencyStats lagStats = LatencyStats.of(lags, config.latencyBudget());
        Map<String, Double> sendLag = new LinkedHashMap<>();
        sendLag.put("p50", lagStats.p50());
        sendLag.put("p95", lagStats.p95());
        sendLag.put("max", lagStats.max());

        long notImmediate = all.stream().filter(o -> !o.immediate()).count();
        double observed = all.isEmpty() ? Double.NaN : (double) notImmediate / all.size();
        // 비관적 락은 애플리케이션에 대기 신호가 없으므로 DB 행 잠금 대기 누적값으로 센다. 다른 전략은 자기 신호를 쓴다.
        if (cell.strategy() == Strategy.PESSIMISTIC && !all.isEmpty()) {
            observed = Math.min(1.0, (double) rowLockWaits / all.size());
        }

        // 요청 하나가 몇 번 다시 물었는가. 한 번 park 되고 깨어나는 전략과 간격을 두고 다시 묻는 전략이 여기서 갈린다.
        Map<String, Double> attempts = new LinkedHashMap<>();
        if (cell.strategy() == Strategy.PESSIMISTIC) {
            // 셈의 출처가 DB 통계여서 요청 단위로 가를 수 없다. 비우고 비웠다는 사실을 남긴다.
            attempts.put("per_request_p50", Double.NaN);
            attempts.put("per_request_p95", Double.NaN);
            attempts.put("total", Double.NaN);
        } else {
            List<Double> perRequest = all.stream().map(o -> (double) o.conflicts()).toList();
            LatencyStats attemptStats = LatencyStats.of(perRequest, config.latencyBudget());
            attempts.put("per_request_p50", attemptStats.p50());
            attempts.put("per_request_p95", attemptStats.p95());
            attempts.put("total", perRequest.stream().mapToDouble(Double::doubleValue).sum());
        }

        Map<Outcome.Kind, Integer> byKind = new EnumMap<>(Outcome.Kind.class);
        for (Outcome.Kind kind : Outcome.Kind.values()) {
            byKind.put(kind, 0);
        }
        for (Outcome outcome : all) {
            byKind.merge(outcome.kind(), 1, Integer::sum);
        }
        long failed = all.stream().filter(o -> !o.success()).count();
        double failureRate = all.isEmpty() ? Double.NaN : (double) failed / all.size();

        return new CellResult(cell, all.size(), KeyPlan.keyCount(samples.get(0).planned(), cell.groupSize()),
                samples.size(), violations, detail,
                latency, histogram, List.copyOf(insufficient), List.copyOf(pooled), spread, exceeded, wait,
                offered, achieved, keptUp, truncated, unfinished, sendLag, observed, attempts,
                failureRate, byKind);
    }

    static double median(double[] values) {
        double[] clean = Arrays.stream(values).filter(v -> !Double.isNaN(v)).sorted().toArray();
        if (clean.length == 0) {
            return Double.NaN;
        }
        int mid = clean.length / 2;
        return clean.length % 2 == 1 ? clean[mid] : (clean[mid - 1] + clean[mid]) / 2.0;
    }

    /** 반복 사이 산포. (최대 - 최소) / 중앙값을 백분율로 적는다. 반복이 하나면 0이다. */
    static double spreadPct(double[] values) {
        double[] clean = Arrays.stream(values).filter(v -> !Double.isNaN(v)).toArray();
        if (clean.length < 2) {
            return clean.length == 0 ? Double.NaN : 0.0;
        }
        double med = median(clean);
        if (med == 0) {
            return 0.0;
        }
        double max = Arrays.stream(clean).max().orElse(0);
        double min = Arrays.stream(clean).min().orElse(0);
        return (max - min) / med * 100.0;
    }

    public Map<String, Object> toJson() {
        Map<String, Object> json = new LinkedHashMap<>();
        Map<String, Object> cellMap = new LinkedHashMap<>();
        cellMap.put("strategy", cell.strategy());
        cellMap.put("arrival_rate", cell.arrivalRate());
        cellMap.put("group_size", cell.groupSize());
        json.put("cell", cellMap);
        Map<String, Object> samplesMap = new LinkedHashMap<>();
        samplesMap.put("requests", requests);
        samplesMap.put("places", places);
        samplesMap.put("runs", runs);
        json.put("samples", samplesMap);
        Map<String, Object> invariant = new LinkedHashMap<>();
        invariant.put("violations", violations);
        invariant.put("disqualified", disqualified());
        if (!violationDetail.isEmpty()) {
            invariant.put("detail", violationDetail);
        }
        json.put("invariant", invariant);
        Map<String, Object> latencyMap = new LinkedHashMap<>(latency);
        Map<String, Object> histogramMap = new LinkedHashMap<>();
        histogramMap.put("edges_ms", LatencyStats.EDGES_MS);
        histogramMap.put("counts", histogram);
        latencyMap.put("histogram", histogramMap);
        latencyMap.put("spread_pct", spreadPct);
        latencyMap.put("spread_exceeded", spreadExceeded);
        latencyMap.put("insufficient", insufficient);
        latencyMap.put("pooled", pooled);
        json.put("latency_ms", latencyMap);
        json.put("wait_ms", waitMs.isEmpty() ? null : waitMs);
        Map<String, Object> load = new LinkedHashMap<>();
        load.put("offered_rps", offeredRate);
        load.put("achieved_rps", achievedRate);
        load.put("kept_up", keptUp);
        load.put("truncated", truncated);
        load.put("unfinished", unfinished);
        load.put("send_lag_ms", sendLag);
        json.put("load", load);
        Map<String, Object> conflict = new LinkedHashMap<>();
        conflict.put("observed", observedConflict);
        conflict.put("attempts", attempts);
        json.put("conflict", conflict);
        Map<String, Object> failure = new LinkedHashMap<>();
        failure.put("rate", failureRate);
        Map<String, Object> kinds = new LinkedHashMap<>();
        failuresByKind.forEach((kind, count) -> {
            if (kind != Outcome.Kind.OK) {
                kinds.put(kind.name().toLowerCase(Locale.ROOT), count);
            }
        });
        kinds.put("violation", violations);
        failure.put("by_kind", kinds);
        json.put("failure", failure);
        return json;
    }

    /** 로그 한 줄. 집계 스크립트가 key=value로 읽는다. */
    public String summaryLine() {
        return String.format(Locale.ROOT,
                "BENCH_SUMMARY strategy=%s rate=%d group=%d places=%d requests=%d violations=%d "
                        + "min=%s p50=%s mean=%s p95=%s p99=%s max=%s overBudget=%s achieved=%s keptUp=%s "
                        + "observedConflict=%s failRate=%s",
                cell.strategy(), cell.arrivalRate(), cell.groupSize(), places, requests, violations,
                fmt(latency.get("min")), fmt(latency.get("p50")), fmt(latency.get("mean")), fmt(latency.get("p95")),
                fmt(latency.get("p99")), fmt(latency.get("max")), fmt(latency.get("over_budget_rate")),
                fmt(achievedRate), keptUp, fmt(observedConflict), fmt(failureRate));
    }

    private static String fmt(Double value) {
        return value == null || value.isNaN() ? "NA" : String.format(Locale.ROOT, "%.4f", value);
    }
}
