package com.thinking.bench;

import java.util.Optional;
import java.util.OptionalLong;

/**
 * 대상 임계 구역을 벤치마크가 호출할 수 있게 감싼 테스트 코드. 명세와 시나리오가 이 한 객체에 들어 있다.
 *
 * 다섯 전략이 같은 픽스처 객체를 받으므로 "동일 조건"은 검사가 아니라 구조로 보장된다.
 *
 * @param <C> 요청 타입
 */
public interface BenchmarkFixture<C> {

    /** keyIndex가 같으면 같은 락 키, 다르면 다른 락 키가 되는 요청을 만든다. seq는 같은 키 안의 순번이다. */
    C request(int keyIndex, int seq);

    /** 요청이 잠글 키. 밖에서 감싸는 전략 어댑터는 이 값으로만 잠근다. 대상 코드의 키 생성을 가져다 쓰지 않는다. */
    Object key(C request);

    /** 대상 임계 구역을 호출한다. 밖에서 감싸는 전략 어댑터는 이 호출을 감싼다. */
    void invoke(C request) throws Exception;

    /** 회차가 끝난 뒤 불변식을 확인한다. */
    InvariantResult check();

    /** 회차 전에 데이터를 초기 상태로 되돌린다. request가 만들 수 있는 모든 키의 선행 데이터를 여기서 준비한다. */
    void reset();

    /**
     * 데이터 접근 코드 자체가 바뀐 전략을 선언한다. 부를 것과 충돌 예외만 대면 라이브러리가 재시도와 측정을 한다.
     *
     * 대상에 그 방식의 코드가 있다고 추출기가 확인한 전략은 비워 둘 수 없다. 게이트가 떨어진다.
     */
    default Optional<VariantSpec<C>> variant(Strategy strategy) {
        return Optional.empty();
    }

    /** 애플리케이션에 대기 신호가 없는 전략을 위해 DB의 행 잠금 대기 누적값을 읽는다. 회차 전후 차이가 충돌 수가 된다. */
    default OptionalLong rowLockWaits() {
        return OptionalLong.empty();
    }
}
