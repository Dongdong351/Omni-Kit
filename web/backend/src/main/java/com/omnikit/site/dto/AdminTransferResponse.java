package com.omnikit.site.dto;

import java.util.List;

/** SITE-020 응답. */
public record AdminTransferResponse(
        NewAdmin newAdmin,
        DemotedAdmin demoted) {

    public record NewAdmin(String userId, String employeeNumber, String authority) {}
    public record DemotedAdmin(String userId, String authority, List<String> groupIds) {}
}
