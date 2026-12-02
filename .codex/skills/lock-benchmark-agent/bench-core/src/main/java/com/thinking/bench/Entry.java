package com.thinking.bench;

/**
 * 임계 구역에 들어간 방식. 전략마다 신호가 다르므로 어댑터가 이 공통 형식으로 바꿔 보고한다.
 *
 * @param immediate  기다리지 않고 바로 들어갔는가. 거짓이면 충돌 한 건으로 센다
 * @param conflicts  들어가기까지 즉시 진입에 실패한 횟수
 * @param waitNanos  들어가기까지 기다린 시간
 */
public record Entry(boolean immediate, int conflicts, long waitNanos) {
    public static final Entry IMMEDIATE = new Entry(true, 0, 0L);
}
