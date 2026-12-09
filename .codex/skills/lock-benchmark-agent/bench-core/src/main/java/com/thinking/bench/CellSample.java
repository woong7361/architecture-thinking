package com.thinking.bench;

import java.util.List;

/**
 * 한 조건을 한 번 실행한 원본 데이터. 집계 전이다.
 *
 * @param elapsedMillis  첫 요청을 보낸 시각부터 마지막 요청이 끝난 시각까지
 * @param sendLagMillis  요청마다 보내기로 한 시각과 실제로 보낸 시각의 차이. 동시에 떠 있는 요청이 상한에 닿으면
 *                       보내는 쪽이 밀리고 그 밀림이 여기 쌓인다. 제시한 속도를 따라갔는지가 이 값에서 나온다
 * @param rowLockWaits   픽스처가 DB 행 잠금 대기를 보고하면 그 누적 차이, 아니면 0
 * @param planned        보내기로 한 요청 수
 * @param truncated      시간 상한에 걸려 보내기를 중간에 멈췄는가. 멈췄으면 그 속도를 따라가지 못한 것이다
 * @param unfinished     상한까지 끝나지 못해 결과를 버린 요청 수. 지연 분포가 위에서 잘렸다는 표시다
 */
public record CellSample(Cell cell, List<Outcome> outcomes, int violations, String violationDetail,
                         double elapsedMillis, List<Double> sendLagMillis, long rowLockWaits,
                         int planned, boolean truncated, int unfinished) {
}
