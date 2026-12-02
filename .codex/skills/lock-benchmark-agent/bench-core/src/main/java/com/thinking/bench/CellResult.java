package com.thinking.bench;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * 한 칸을 여러 번 실행한 결과를 집계한 것. 통계마다 반복 사이 중앙값을 적고 산포를 따로 적는다.
 * 스코어카드 JSON의 칸 하나가 이 객체다.
 */
public record CellResult(Cell cell, int requests, int rounds, int runs, int violations, String violationDetail,
                         Map<String, Double> latency, long[] histogram, List<String> insufficient,
                         Map<String, Double> spreadPct, List<String> spreadExceeded, Map<String, Double> waitMs,
                         Map<String, Double> throughput, double designedConflict, double observedConflict,
                         double failureRate, Map<Outcome.Kind, Integer> failuresByKind) {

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
        List<Double> allRounds = new ArrayList<>();
        int violations = 0;
        String detail = "";
        int rounds = 0;
        long rowLockWaits = 0;
        for (CellSample sample : samples) {
            List<Double> latencies = sample.outcomes().stream().map(Outcome::latencyMillis).toList();
            perRun.add(LatencyStats.of(latencies, config.latencyBudget()));
            all.addAll(sample.outcomes());
            allRounds.addAll(sample.roundMillis());
            violations += sample.violations();
            if (detail.isEmpty()) {
                detail = sample.violationDetail();
            }
            rounds += sample.rounds();
            rowLockWaits += sample.rowLockWaits();
        }

        Map<String, Double> latency = new LinkedHashMap<>();
        Map<String, Double> spread = new LinkedHashMap<>();
        List<String> exceeded = new ArrayList<>();
        for (String name : LatencyStats.NAMES) {
            double[] values = perRun.stream().mapToDouble(s -> s.value(name)).toArray();
            latency.put(name, median(values));
            if (List.of("p50", "p95", "p99", "max").contains(name)) {
                double pct = spreadPct(values);
                spread.put(name, pct);
                if (!Double.isNaN(pct) && pct > config.spreadThresholdPct()) {
                    exceeded.add(name);
                }
            }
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

        Map<String, Double> throughput = new LinkedHashMap<>();
        double[] rps = allRounds.stream().mapToDouble(ms -> cell.contention() / ms * 1000.0).toArray();
        throughput.put("median_round", median(rps));
        throughput.put("min_round", Arrays.stream(rps).min().orElse(Double.NaN));

        long notImmediate = all.stream().filter(o -> !o.immediate()).count();
        double observed = all.isEmpty() ? Double.NaN : (double) notImmediate / all.size();
        // 비관적 락은 애플리케이션에 대기 신호가 없으므로 DB 행 잠금 대기 누적값으로 센다. 다른 전략은 자기 신호를 쓴다.
        if (cell.strategy() == Strategy.PESSIMISTIC && !all.isEmpty()) {
            observed = Math.min(1.0, (double) rowLockWaits / all.size());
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

        return new CellResult(cell, all.size(), rounds, samples.size(), violations, detail, latency, histogram,
                perRun.get(0).insufficient(), spread, exceeded, wait, throughput,
                KeyPlan.designedConflict(KeyPlan.assign(cell.contention(), cell.conflictRate())), observed,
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
        cellMap.put("contention", cell.contention());
        cellMap.put("conflict_rate", cell.conflictRate());
        json.put("cell", cellMap);
        Map<String, Object> samplesMap = new LinkedHashMap<>();
        samplesMap.put("requests", requests);
        samplesMap.put("rounds", rounds);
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
        json.put("latency_ms", latencyMap);
        json.put("wait_ms", waitMs.isEmpty() ? null : waitMs);
        json.put("throughput_rps", throughput);
        Map<String, Object> conflict = new LinkedHashMap<>();
        conflict.put("designed", designedConflict);
        conflict.put("observed", observedConflict);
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
                "BENCH_SUMMARY strategy=%s contention=%d conflict=%.2f requests=%d violations=%d "
                        + "min=%s p50=%s mean=%s p95=%s p99=%s max=%s overBudget=%s observedConflict=%s failRate=%s",
                cell.strategy(), cell.contention(), cell.conflictRate(), requests, violations,
                fmt(latency.get("min")), fmt(latency.get("p50")), fmt(latency.get("mean")), fmt(latency.get("p95")),
                fmt(latency.get("p99")), fmt(latency.get("max")), fmt(latency.get("over_budget_rate")),
                fmt(observedConflict), fmt(failureRate));
    }

    private static String fmt(Double value) {
        return value == null || value.isNaN() ? "NA" : String.format(Locale.ROOT, "%.4f", value);
    }
}
