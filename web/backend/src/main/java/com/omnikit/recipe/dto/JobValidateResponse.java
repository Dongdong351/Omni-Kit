package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/**
 * JOB-007 / JOB-009 공통 응답. errors 가 비어 있으면 valid=true.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record JobValidateResponse(
        boolean valid,
        List<Issue> errors,
        List<Issue> warnings) {

    public record Issue(String code, String target, String message) {}
}
