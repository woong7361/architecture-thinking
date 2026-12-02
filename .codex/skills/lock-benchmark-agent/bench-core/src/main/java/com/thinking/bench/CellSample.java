package com.thinking.bench;

import java.util.List;

/**
 * 한 칸을 한 번 실행한 원본 데이터. 집계 전이다.
 *
 * @param rowLockWaits 픽스처가 DB 행 잠금 대기를 보고하면 그 누적 차이, 아니면 0
 */
public record CellSample(Cell cell, int rounds, List<Outcome> outcomes, int violations, String violationDetail,
                         List<Double> roundMillis, long rowLockWaits) {
}
