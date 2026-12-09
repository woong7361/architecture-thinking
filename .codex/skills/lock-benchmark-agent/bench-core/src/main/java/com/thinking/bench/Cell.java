package com.thinking.bench;

/**
 * 측정 조건 하나. 전략 하나와 부하 하나의 교차점이다.
 *
 * @param arrivalRate 초당 보내는 요청 수. 사용자가 얼마나 들어오는지를 적은 값이고 설정에서 온다
 * @param groupSize   한 자리를 함께 노리는 요청 수. 수요가 얼마나 한곳에 쏠리는지를 적은 값이다
 */
public record Cell(Strategy strategy, int arrivalRate, int groupSize) {
    public String id() {
        return strategy + "/" + arrivalRate + "ps/g" + groupSize;
    }

    /** 이 조건에서 쓰이는 자리의 수. 보내는 요청 수에 따라 달라진다. */
    public int places(int totalRequests) {
        return KeyPlan.keyCount(totalRequests, groupSize);
    }
}
