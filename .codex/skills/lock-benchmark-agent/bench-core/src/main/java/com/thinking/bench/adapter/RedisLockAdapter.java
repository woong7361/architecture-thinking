package com.thinking.bench.adapter;

import com.thinking.bench.Entry;
import com.thinking.bench.LockAdapter;
import com.thinking.bench.LockNotAcquiredException;
import com.thinking.bench.ThrowingRunnable;
import io.lettuce.core.ScriptOutputType;
import io.lettuce.core.SetArgs;
import io.lettuce.core.api.sync.RedisCommands;
import java.time.Duration;
import java.util.UUID;

/**
 * 직접 구현한 단순 Redis 스핀 락. SET NX PX로 잡고 토큰을 확인하는 Lua로 푼다.
 * 획득 대기 시간 안에 잡지 못하면 요청을 포기한다. Station 2-3 G-1의 RedisSpinLock과 같은 동작이다.
 */
public final class RedisLockAdapter implements LockAdapter {
    private static final String RELEASE_IF_OWNED = """
            if redis.call("get", KEYS[1]) == ARGV[1] then
                return redis.call("del", KEYS[1])
            else
                return 0
            end
            """;

    private final RedisCommands<String, String> commands;
    private final Duration lease;
    private final Duration retryInterval;
    private final Duration acquireWait;
    private final String keyPrefix;

    public RedisLockAdapter(RedisCommands<String, String> commands, Duration lease, Duration retryInterval,
                            Duration acquireWait, String keyPrefix) {
        this.commands = commands;
        this.lease = lease;
        this.retryInterval = retryInterval;
        this.acquireWait = acquireWait;
        this.keyPrefix = keyPrefix;
    }

    @Override
    public Entry around(Object key, ThrowingRunnable work) throws Exception {
        String redisKey = keyPrefix + key;
        String token = UUID.randomUUID().toString();
        long before = System.nanoTime();
        long deadline = before + acquireWait.toNanos();
        int conflicts = 0;
        while (true) {
            String stored = commands.set(redisKey, token, SetArgs.Builder.nx().px(lease.toMillis()));
            if ("OK".equals(stored)) {
                break;
            }
            conflicts++;
            if (System.nanoTime() >= deadline) {
                throw new LockNotAcquiredException("redis lock not acquired within " + acquireWait + ": " + redisKey);
            }
            Thread.sleep(retryInterval);
        }
        long waited = System.nanoTime() - before;
        try {
            work.run();
            return new Entry(conflicts == 0, conflicts, waited);
        } finally {
            commands.eval(RELEASE_IF_OWNED, ScriptOutputType.INTEGER, new String[] {redisKey}, token);
        }
    }
}
