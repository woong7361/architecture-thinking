package com.thinking.bench;

@FunctionalInterface
public interface ThrowingRunnable {
    void run() throws Exception;
}
