package com.thinking.bench;

/** 데이터 접근 코드 자체가 바뀐 전략의 호출. 비관적 락과 낙관적 락이 여기에 해당한다. */
@FunctionalInterface
public interface VariantInvoker<C> {
    Entry invoke(C request) throws Exception;
}
