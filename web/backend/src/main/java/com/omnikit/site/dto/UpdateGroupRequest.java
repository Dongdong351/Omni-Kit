package com.omnikit.site.dto;

import jakarta.validation.constraints.Size;

/** SITE-023 request. */
public record UpdateGroupRequest(
        @Size(max = 100) String name,
        @Size(max = 500) String description) {

    public boolean isEmpty() {
        return name == null && description == null;
    }
}
