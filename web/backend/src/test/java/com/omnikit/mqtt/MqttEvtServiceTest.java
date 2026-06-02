package com.omnikit.mqtt;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.omnikit.recipe.entity.RecipeLog;
import com.omnikit.recipe.entity.RobotRecipe;
import com.omnikit.recipe.repository.RecipeLogRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import com.omnikit.websocket.WsBroadcaster;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.Spy;
import org.mockito.junit.jupiter.MockitoExtension;
import org.mockito.junit.jupiter.MockitoSettings;
import org.mockito.quality.Strictness;

/**
 * MqttEvtService JOB 이벤트 핸들러 단위 테스트.
 * 브로커 없이 mock 으로만 동작 — correlationId → robotRecipeId 매핑 후 DB 갱신·WS broadcast 흐름 검증.
 */
@ExtendWith(MockitoExtension.class)
@MockitoSettings(strictness = Strictness.LENIENT)
class MqttEvtServiceTest {

    @Mock RobotRepository robotRepository;
    @Mock RobotStatusRepository robotStatusRepository;
    @Mock RecipeLogRepository recipeLogRepository;
    @Mock RobotRecipeRepository robotRecipeRepository;
    @Mock WsBroadcaster wsBroadcaster;
    @Mock EntityManager entityManager;
    @Mock Query nativeQuery;

    @Spy ObjectMapper objectMapper = new ObjectMapper().registerModule(new JavaTimeModule());

    @InjectMocks MqttEvtService mqttEvtService;

    private static final long EXECUTION_ID = 123_456_789L;
    private static final long ROBOT_ID     = 987_654_321L;
    private static final UUID USER_ID      = UUID.randomUUID();
    private static final String TOPIC      = "omnikit/ur5_main";

    private RobotRecipe robotRecipe;

    @BeforeEach
    void setUp() {
        robotRecipe = RobotRecipe.create(EXECUTION_ID, ROBOT_ID, 100L, USER_ID);
        when(robotRecipeRepository.findById(EXECUTION_ID)).thenReturn(Optional.of(robotRecipe));
    }

    private void stubNativeQuery() {
        when(entityManager.createNativeQuery(anyString())).thenReturn(nativeQuery);
        when(nativeQuery.setParameter(anyString(), any())).thenReturn(nativeQuery);
    }

    // ── retained 스킵 ─────────────────────────────────────────────────────

    @Test
    void retained_event_is_skipped() {
        mqttEvtService.handleEvent(TOPIC, "{}", true);
        verifyNoInteractions(recipeLogRepository, robotRecipeRepository);
    }

    // ── JOB_STARTED ───────────────────────────────────────────────────────

    @Test
    void jOB_STARTED_inserts_STARTED_log_and_broadcasts_progress() {
        mqttEvtService.handleEvent(TOPIC, jobEventJson("JOB_STARTED", null, null, null), false);

        ArgumentCaptor<RecipeLog> cap = ArgumentCaptor.forClass(RecipeLog.class);
        verify(recipeLogRepository).save(cap.capture());
        assertThat(cap.getValue().getTitle()).isEqualTo("STARTED");
        assertThat(cap.getValue().getSeverity()).isEqualTo("INFO");

        verify(wsBroadcaster).broadcastExecutionProgress(
                eq(EXECUTION_ID), eq("STARTED"), anyString(), any(), any());
    }

    // ── JOB_COMPLETED ─────────────────────────────────────────────────────

    @Test
    void jOB_COMPLETED_inserts_SUCCESS_log_updates_robot_IDLE_and_broadcasts() {
        stubNativeQuery();
        mqttEvtService.handleEvent(TOPIC, jobEventJson("JOB_COMPLETED", "SUCCESS", null, 3), false);

        ArgumentCaptor<RecipeLog> cap = ArgumentCaptor.forClass(RecipeLog.class);
        verify(recipeLogRepository).save(cap.capture());
        assertThat(cap.getValue().getTitle()).isEqualTo("SUCCESS");

        verify(entityManager).createNativeQuery(contains("IDLE"));
        verify(nativeQuery).executeUpdate();

        verify(wsBroadcaster).broadcastRobotStatus(ROBOT_ID);
        verify(wsBroadcaster).broadcastExecutionProgress(
                eq(EXECUTION_ID), eq("SUCCESS"), anyString(), any(), any());
    }

    @Test
    void jOB_COMPLETED_content_contains_stepsExecuted() {
        stubNativeQuery();
        mqttEvtService.handleEvent(TOPIC, jobEventJson("JOB_COMPLETED", "SUCCESS", null, 5), false);

        ArgumentCaptor<RecipeLog> cap = ArgumentCaptor.forClass(RecipeLog.class);
        verify(recipeLogRepository).save(cap.capture());
        assertThat(cap.getValue().getContent()).contains("5");
    }

    // ── JOB_FAILED ────────────────────────────────────────────────────────

    @Test
    void jOB_FAILED_inserts_FAILED_log_updates_robot_ERROR_and_broadcasts() {
        stubNativeQuery();
        mqttEvtService.handleEvent(TOPIC, jobEventJson("JOB_FAILED", "FAILURE", "RB-400", null), false);

        ArgumentCaptor<RecipeLog> cap = ArgumentCaptor.forClass(RecipeLog.class);
        verify(recipeLogRepository).save(cap.capture());
        assertThat(cap.getValue().getTitle()).isEqualTo("FAILED");
        assertThat(cap.getValue().getSeverity()).isEqualTo("ERROR");

        verify(entityManager).createNativeQuery(contains("ERROR"));
        verify(nativeQuery).executeUpdate();

        verify(wsBroadcaster).broadcastRobotStatus(ROBOT_ID);
        verify(wsBroadcaster).broadcastExecutionProgress(
                eq(EXECUTION_ID), eq("FAILED"), anyString(), any(), any());
    }

    @Test
    void jOB_FAILED_content_contains_errorCode() {
        stubNativeQuery();
        mqttEvtService.handleEvent(TOPIC, jobEventJson("JOB_FAILED", "FAILURE", "RB-400", null), false);

        ArgumentCaptor<RecipeLog> cap = ArgumentCaptor.forClass(RecipeLog.class);
        verify(recipeLogRepository).save(cap.capture());
        assertThat(cap.getValue().getContent()).contains("RB-400");
    }

    // ── 예외 케이스 ───────────────────────────────────────────────────────

    @Test
    void missing_correlationId_is_ignored() {
        String json = """
                {"messageId":"abc","payload":{"eventType":"JOB_COMPLETED","result":"SUCCESS"}}
                """;
        mqttEvtService.handleEvent(TOPIC, json, false);
        verifyNoInteractions(recipeLogRepository);
    }

    @Test
    void non_numeric_correlationId_is_ignored() {
        String json = """
                {"correlationId":"not-a-number","payload":{"eventType":"JOB_COMPLETED","result":"SUCCESS"}}
                """;
        mqttEvtService.handleEvent(TOPIC, json, false);
        verifyNoInteractions(recipeLogRepository);
    }

    @Test
    void unknown_robotRecipeId_is_ignored() {
        when(robotRecipeRepository.findById(EXECUTION_ID)).thenReturn(Optional.empty());
        mqttEvtService.handleEvent(TOPIC, jobEventJson("JOB_COMPLETED", "SUCCESS", null, null), false);
        verifyNoInteractions(recipeLogRepository);
    }

    // ── 헬퍼 ──────────────────────────────────────────────────────────────

    private static String jobEventJson(String eventType, String result,
                                       String errorCode, Integer stepsExecuted) {
        StringBuilder sb = new StringBuilder();
        sb.append("{\"correlationId\":\"").append(EXECUTION_ID).append("\",");
        sb.append("\"payload\":{\"eventType\":\"").append(eventType).append("\"");
        if (result != null)        sb.append(",\"result\":\"").append(result).append("\"");
        if (errorCode != null)     sb.append(",\"errorCode\":\"").append(errorCode).append("\"");
        if (stepsExecuted != null) sb.append(",\"stepsExecuted\":").append(stepsExecuted);
        sb.append("}}");
        return sb.toString();
    }
}
