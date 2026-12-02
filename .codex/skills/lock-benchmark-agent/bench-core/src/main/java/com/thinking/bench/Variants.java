package com.thinking.bench;

/** 선언된 변형을 실행한다. 재시도와 충돌 셈과 결과 조립이 여기 한 자리에 있다. */
public final class Variants {
    private Variants() {
    }

    /**
     * 변형을 부르고 결과를 만든다.
     *
     * 대기는 버린 시도에 쓴 시간의 합이다. 성공한 시도의 시간은 작업이고 기다림이 아니다. 재시도를 다 쓰고도
     * 충돌하면 재시도 소진으로 바꿔 던진다. 선언하지 않은 예외는 그대로 올려보낸다.
     */
    public static <C> Entry invoke(VariantSpec<C> spec, C request) throws Exception {
        int conflicts = 0;
        long burntNanos = 0;
        for (int attempt = 1; attempt <= spec.maxAttempts(); attempt++) {
            long started = System.nanoTime();
            try {
                spec.call().accept(request);
                return new Entry(conflicts == 0, conflicts, burntNanos);
            } catch (Exception e) {
                if (spec.conflict() == null || !spec.conflict().isInstance(e)) {
                    throw e;
                }
                conflicts++;
                burntNanos += System.nanoTime() - started;
                if (attempt == spec.maxAttempts()) {
                    throw new RetryExhaustedException(
                            "retries exhausted after " + attempt + " attempts on " + spec.conflict().getSimpleName(),
                            e);
                }
            }
        }
        throw new IllegalStateException("unreachable");
    }
}
