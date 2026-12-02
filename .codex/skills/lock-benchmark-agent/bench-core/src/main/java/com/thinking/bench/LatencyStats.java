package com.thinking.bench;

import java.time.Duration;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * 지연 분포. 숫자 하나가 아니라 분포 전체를 적고, 백분위는 표본이 충분할 때만 낸다.
 * 백분위 p 위에 표본이 10건은 있어야 하므로 n·(1-p) >= 10일 때만 값을 낸다. 못 내면 NaN이고 insufficient에 이름이 들어간다.
 */
public record LatencyStats(int samples, double min, double p50, double mean, double p90, double p95, double p99,
                           double max, double tailRatio, double overBudgetRate, long[] histogram,
                           List<String> insufficient) {

    /** 히스토그램 구간 경계. 실행마다 바뀌면 두 표를 나란히 놓을 수 없으므로 고정한다. 마지막 구간은 1000ms 이상이다. */
    public static final double[] EDGES_MS = {0, 2, 5, 10, 20, 50, 100, 200, 500, 1000};

    public static LatencyStats of(List<Double> millis, Duration budget) {
        int n = millis.size();
        if (n == 0) {
            return new LatencyStats(0, Double.NaN, Double.NaN, Double.NaN, Double.NaN, Double.NaN, Double.NaN,
                    Double.NaN, Double.NaN, Double.NaN, new long[EDGES_MS.length], List.of("p50", "p90", "p95", "p99"));
        }
        double[] sorted = millis.stream().mapToDouble(Double::doubleValue).sorted().toArray();
        double sum = 0;
        long over = 0;
        double budgetMs = budget.toNanos() / 1_000_000.0;
        long[] histogram = new long[EDGES_MS.length];
        for (double v : sorted) {
            sum += v;
            if (v > budgetMs) {
                over++;
            }
            histogram[bucket(v)]++;
        }
        List<String> insufficient = new ArrayList<>();
        double p50 = percentile(sorted, 0.50);
        double p90 = enough(n, 0.90) ? percentile(sorted, 0.90) : missing(insufficient, "p90");
        double p95 = enough(n, 0.95) ? percentile(sorted, 0.95) : missing(insufficient, "p95");
        double p99 = enough(n, 0.99) ? percentile(sorted, 0.99) : missing(insufficient, "p99");
        double tail = Double.isNaN(p99) ? Double.NaN : p99 / p50;
        return new LatencyStats(n, sorted[0], p50, sum / n, p90, p95, p99, sorted[n - 1], tail,
                (double) over / n, histogram, List.copyOf(insufficient));
    }

    /** 가장 가까운 순위. 정렬된 값에서 ceil(p·n)번째다. */
    static double percentile(double[] sorted, double p) {
        int rank = (int) Math.ceil(p * sorted.length);
        return sorted[Math.max(0, Math.min(sorted.length - 1, rank - 1))];
    }

    static boolean enough(int n, double p) {
        return n * (1.0 - p) >= 10.0 - 1e-9;
    }

    static int bucket(double v) {
        int index = 0;
        for (int i = 0; i < EDGES_MS.length; i++) {
            if (v >= EDGES_MS[i]) {
                index = i;
            }
        }
        return index;
    }

    private static double missing(List<String> insufficient, String name) {
        insufficient.add(name);
        return Double.NaN;
    }

    /** 통계 이름으로 값을 꺼낸다. 반복 사이 중앙값과 산포를 낼 때 쓴다. */
    public double value(String name) {
        return switch (name) {
            case "min" -> min;
            case "p50" -> p50;
            case "mean" -> mean;
            case "p90" -> p90;
            case "p95" -> p95;
            case "p99" -> p99;
            case "max" -> max;
            case "tail_ratio" -> tailRatio;
            case "over_budget_rate" -> overBudgetRate;
            default -> throw new IllegalArgumentException("unknown statistic " + name);
        };
    }

    public static final List<String> NAMES =
            List.of("min", "p50", "mean", "p90", "p95", "p99", "max", "tail_ratio", "over_budget_rate");

    @Override
    public String toString() {
        return "LatencyStats" + Arrays.toString(new double[] {min, p50, mean, p90, p95, p99, max});
    }
}
