package com.thinking.bench;

/**
 * 요청마다 어느 자리를 노리는지 배정한다. 자리는 락 키 하나다.
 *
 * 한 자리에 groupSize 건이 몰리고, 그만큼 보낸 뒤 다음 자리로 넘어간다. 그래서 자리마다 선행 상태가 늘 처음
 * 상태이고, 보내는 중간에 데이터를 되돌릴 필요가 없다.
 *
 * 되돌리기를 없앤 이유가 있다. 요청을 정해진 속도로 계속 보내는 동안 데이터를 되돌리면 그 사이에 떠 있는
 * 요청이 깨진다. 그렇다고 되돌리지 않고 한 자리를 계속 쓰면, 첫 두 건만 "없으면 만든다"를 겪고 그 뒤로는
 * 이미 있는 행을 읽기만 해서 경쟁이 사라진다. 자리를 넘기면 둘 다 피한다.
 *
 * 충돌을 설정으로 지정하지 않는다. 같은 자리를 노리는 요청들이 시간상 얼마나 붙어 들어오는지가 보내는 속도와
 * groupSize 로 정해지고, 그것들이 실제로 겹치는지는 임계 구역이 얼마나 걸리는지에 달린다. 그래서 충돌은
 * 입력이 아니라 측정값이다.
 */
public final class KeyPlan {
    private KeyPlan() {
    }

    /** index 번째 요청이 노리는 자리. groupSize 건마다 다음 자리로 넘어간다. */
    public static int keyFor(int index, int groupSize) {
        return index / Math.max(1, groupSize);
    }

    /** 요청 totalRequests 건을 보내는 동안 쓰이는 자리의 수. reset 이 준비해야 하는 수다. */
    public static int keyCount(int totalRequests, int groupSize) {
        int size = Math.max(1, groupSize);
        return (totalRequests + size - 1) / size;
    }
}
