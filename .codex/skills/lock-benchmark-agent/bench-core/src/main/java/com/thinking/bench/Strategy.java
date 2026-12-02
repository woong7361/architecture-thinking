package com.thinking.bench;

/** 다섯 전략과 비교 기준인 전략 없음. */
public enum Strategy {
    NONE(Kind.EXTERNAL),
    SYNCHRONIZED(Kind.EXTERNAL),
    REENTRANT_LOCK(Kind.EXTERNAL),
    REDIS(Kind.EXTERNAL),
    PESSIMISTIC(Kind.VARIANT),
    OPTIMISTIC(Kind.VARIANT);

    /** EXTERNAL은 임계 구역을 밖에서 감싸고, VARIANT는 데이터 접근 코드 자체가 바뀐 변형을 픽스처가 제공한다. */
    public enum Kind { EXTERNAL, VARIANT }

    private final Kind kind;

    Strategy(Kind kind) {
        this.kind = kind;
    }

    public Kind kind() {
        return kind;
    }

    /** 한 JVM 안에서만 효력이 있는 전략. 인스턴스가 둘 이상이면 후보에서 빠진다. */
    public boolean jvmLocal() {
        return this == SYNCHRONIZED || this == REENTRANT_LOCK;
    }
}
