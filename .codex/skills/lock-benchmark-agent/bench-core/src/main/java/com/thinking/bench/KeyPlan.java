package com.thinking.bench;

/**
 * 요청 N건에 키를 배정한다. 충돌율 r이면 round(N·r)건이 키 0을 함께 쓰고 나머지는 저마다 다른 키를 쓴다.
 * 키를 함께 쓰는 요청이 하나뿐이면 충돌할 상대가 없으므로 0으로 본다.
 */
public final class KeyPlan {
    private KeyPlan() {
    }

    public static int[] assign(int requests, double conflictRate) {
        int shared = (int) Math.round(requests * conflictRate);
        if (shared < 2) {
            shared = 0;
        }
        int[] plan = new int[requests];
        int next = shared > 0 ? 1 : 0;
        for (int i = 0; i < requests; i++) {
            plan[i] = i < shared ? 0 : next++;
        }
        return plan;
    }

    /** 배정이 쓰는 키의 수. reset이 선행 데이터를 준비해야 하는 키의 수다. */
    public static int keyCount(int[] plan) {
        int max = -1;
        for (int k : plan) {
            max = Math.max(max, k);
        }
        return max + 1;
    }

    /** 반올림 뒤의 실제 설계 충돌율. 키를 함께 쓰는 요청의 비율이다. */
    public static double designedConflict(int[] plan) {
        if (plan.length == 0) {
            return 0.0;
        }
        int shared = 0;
        for (int k : plan) {
            if (k == 0) {
                shared++;
            }
        }
        return shared < 2 ? 0.0 : (double) shared / plan.length;
    }
}
