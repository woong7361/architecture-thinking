package com.thinking.bench;

import java.io.PrintStream;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 격자 전체를 돌려 스코어카드를 만든다. 전략 × 경합 수 × 충돌율의 칸마다 runs번 실행해 집계한다.
 * 칸을 못 채우면 비우고 이유를 적는다. 커버리지 게이트는 모든 칸이 채워졌거나 이유와 함께 비었는지를 센다.
 */
public final class GridRunner {

    public record EmptyCell(Cell cell, String reason) {
    }

    public record Scorecard(List<CellResult> cells, List<EmptyCell> empty, int expected,
                            Map<String, Object> environment) {

        /** 커버리지. 기대한 칸 수와 채운 칸 수와 빈 칸 수가 맞아야 한다. */
        public boolean covered() {
            return cells.size() + empty.size() == expected;
        }

        public Map<String, Object> toJson() {
            Map<String, Object> json = new LinkedHashMap<>();
            json.put("environment", environment);
            Map<String, Object> coverage = new LinkedHashMap<>();
            coverage.put("expected", expected);
            coverage.put("measured", cells.size());
            coverage.put("empty", empty.size());
            coverage.put("covered", covered());
            json.put("coverage", coverage);
            json.put("cells", cells.stream().map(CellResult::toJson).toList());
            json.put("empty", empty.stream().map(e -> {
                Map<String, Object> m = new LinkedHashMap<>();
                m.put("strategy", e.cell().strategy());
                m.put("contention", e.cell().contention());
                m.put("conflict_rate", e.cell().conflictRate());
                m.put("reason", e.reason());
                return m;
            }).toList());
            return json;
        }
    }

    private final GridConfig config;
    private final PrintStream out;

    public GridRunner(GridConfig config, PrintStream out) {
        this.config = config;
        this.out = out;
    }

    public <C> Scorecard run(BenchmarkFixture<C> fixture, Map<Strategy, LockAdapter> adapters,
                             Map<String, Object> environment) throws InterruptedException {
        CellRunner runner = new CellRunner(config);
        List<CellResult> cells = new ArrayList<>();
        List<EmptyCell> empty = new ArrayList<>();
        int expected = config.strategies().size() * config.contentions().size() * config.conflictRates().size();

        for (Strategy strategy : config.strategies()) {
            LockAdapter adapter = adapters.get(strategy);
            boolean reportsWait = strategy.kind() == Strategy.Kind.EXTERNAL
                    ? adapter != null && adapter.reportsWait()
                    : strategy == Strategy.OPTIMISTIC;
            for (int contention : config.contentions()) {
                for (double rate : config.conflictRates()) {
                    Cell cell = new Cell(strategy, contention, rate);
                    List<CellSample> samples = new ArrayList<>();
                    String reason = null;
                    for (int run = 0; run < config.runs() && reason == null; run++) {
                        try {
                            samples.add(runner.run(fixture, cell, adapter));
                        } catch (UnsupportedStrategyException | CellTimeoutException e) {
                            reason = e.getMessage();
                        }
                    }
                    if (reason != null) {
                        empty.add(new EmptyCell(cell, reason));
                        out.println("BENCH_EMPTY strategy=" + strategy + " contention=" + contention
                                + " conflict=" + rate + " reason=\"" + reason + "\"");
                        continue;
                    }
                    CellResult result = CellResult.aggregate(samples, config, reportsWait);
                    cells.add(result);
                    out.println(result.summaryLine());
                }
            }
        }
        return new Scorecard(cells, empty, expected, environment);
    }
}
