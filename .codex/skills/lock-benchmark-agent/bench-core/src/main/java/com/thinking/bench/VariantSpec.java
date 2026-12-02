package com.thinking.bench;

/**
 * 변형을 선언으로 적는다. 대상의 어느 코드를 부르고 어떤 예외가 충돌인지만 대면 된다.
 *
 * 전에는 픽스처가 변형을 코드로 썼다. 재시도 루프를 돌리고 충돌을 세고 시간을 재서 결과 객체를 조립하는
 * 일까지 맡았는데, 그 가운데 대상마다 다른 것은 부를 것과 충돌 예외 둘뿐이고 나머지는 하네스가 이미 아는
 * 일이다. 생성기가 결과 객체를 만들지 않으므로 그 타입의 원문을 읽을 필요도 없다.
 *
 * @param call        대상의 그 코드를 부른다
 * @param conflict    이 예외가 충돌이다. 재시도하지 않는 방식이면 null
 * @param maxAttempts 이 횟수까지 다시 부른다. 1 이면 재시도 없음
 */
public record VariantSpec<C>(ThrowingConsumer<C> call, Class<? extends Exception> conflict, int maxAttempts) {

    public VariantSpec {
        if (call == null) {
            throw new IllegalArgumentException("call must not be null");
        }
        if (maxAttempts < 1) {
            throw new IllegalArgumentException("maxAttempts must be at least 1");
        }
        if (conflict == null && maxAttempts > 1) {
            throw new IllegalArgumentException("재시도하려면 어떤 예외가 충돌인지 선언해야 한다");
        }
    }

    /** 한 번만 부른다. 기다림이 호출자에게 보이지 않는 방식에 쓴다. 충돌은 저장소 쪽 지표로 센다. */
    public static <C> VariantSpec<C> once(ThrowingConsumer<C> call) {
        return new VariantSpec<>(call, null, 1);
    }

    /** 선언한 예외가 나면 상한까지 다시 부른다. 버린 시도에 쓴 시간이 대기가 된다. */
    public static <C> VariantSpec<C> retrying(ThrowingConsumer<C> call, Class<? extends Exception> conflict,
                                              int maxAttempts) {
        return new VariantSpec<>(call, conflict, maxAttempts);
    }
}
