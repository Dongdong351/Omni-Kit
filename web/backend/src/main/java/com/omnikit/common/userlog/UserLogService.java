package com.omnikit.common.userlog;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.security.SecureRandom;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * user_log 인서트 유틸 (정책 9-a, P-CMN-06 감사 카탈로그).
 *
 * <p>1차 MVP {@code log_id} 발급: 시퀀스 부재로 애플리케이션이 BIGINT 후보 (epoch ms + 랜덤) 생성.
 * 충돌 가능성 사실상 0 (~10^-15). 추후 운영팀이 시퀀스 도입 시 본 클래스만 교체.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class UserLogService {

    private static final SecureRandom RANDOM = new SecureRandom();

    private final UserLogRepository userLogRepository;
    private final ObjectMapper objectMapper;

    /** 그룹 ID 가 결정될 수 있을 때만 호출. 결정 불가 컨텍스트(admin + NULL 그룹 로봇 등)는 {@link #safeLog} 사용. */
    @Transactional(propagation = Propagation.REQUIRED)
    public Long log(Long groupId, UUID userId, String logType, String title, Object content, Severity severity) {
        long logId = generateLogId();
        String contentJson = content == null ? null : serialize(content);
        UserLog entry = UserLog.builder()
                .logId(logId)
                .groupId(groupId)
                .userId(userId)
                .logType(logType)
                .title(title)
                .content(contentJson)
                .severity(severity.name())
                .build();
        userLogRepository.save(entry);
        return logId;
    }

    /**
     * 그룹 ID 가 결정 불가하면 audit 를 조용히 스킵 (운영 경고만 출력).
     * 1차 MVP 컨벤션 — 인프라 #13 에서 fallback 그룹 도입 시 정합.
     */
    @Transactional(propagation = Propagation.REQUIRED)
    public Long safeLog(Long groupId, UUID userId, String logType, String title, Object content, Severity severity) {
        if (groupId == null) {
            log.warn("user_log skipped (no group context) userId={} type={} title={}", userId, logType, title);
            return null;
        }
        return log(groupId, userId, logType, title, content, severity);
    }

    private long generateLogId() {
        long ts = System.currentTimeMillis();
        long rand = RANDOM.nextInt(1 << 20);
        return (ts << 20) | rand;
    }

    private String serialize(Object content) {
        try {
            return objectMapper.writeValueAsString(content);
        } catch (JsonProcessingException e) {
            log.warn("user_log content serialize failed: {}", e.getMessage());
            return null;
        }
    }

    public enum Severity {
        INFO,
        WARN,
        ERROR,
        CRITICAL
    }
}
