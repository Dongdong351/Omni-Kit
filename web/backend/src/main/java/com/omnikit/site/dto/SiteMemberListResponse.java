package com.omnikit.site.dto;

import java.util.List;

/** SITE-011 응답 envelope. 프런트 getSiteMembers 가 `{ items }` 형태로 unwrap. */
public record SiteMemberListResponse(List<SiteMemberResponse> items) {
}
