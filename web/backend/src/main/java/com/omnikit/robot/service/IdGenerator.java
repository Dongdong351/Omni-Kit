package com.omnikit.robot.service;

/**
 * @deprecated {@link com.omnikit.common.id.IdGenerator} 로 이전. import 경로만 교체.
 */
@Deprecated(forRemoval = true)
final class IdGenerator {

    private IdGenerator() {}

    static long nextId() {
        return com.omnikit.common.id.IdGenerator.nextId();
    }
}
