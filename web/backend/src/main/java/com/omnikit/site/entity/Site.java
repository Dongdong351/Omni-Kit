package com.omnikit.site.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

/**
 * 사업장 (site 테이블, omni-kit.sql §1 도메인 1).
 *
 * <p>1차 MVP는 단일 사이트 가정 (정책 user-3-b). 신규 사이트·첫 admin은 운영팀 DB seed.
 * {@code site_code}는 영구 불변 (정책 user-1-a, 글로벌 UNIQUE).
 */
@Entity
@Table(name = "site")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Site {

    @Id
    @Column(name = "site_id")
    private Long siteId;

    /** 로그인 식별자. 영구 불변. 글로벌 UNIQUE. (정책 user-1-a) */
    @Column(name = "site_code", nullable = false, updatable = false, unique = true)
    private String siteCode;

    @Column(nullable = false)
    private String name;

    @Column(nullable = false)
    private String address;

    @Column(name = "contact_number", nullable = false)
    private String contactNumber;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @UpdateTimestamp
    @Column(name = "updated_at")
    private OffsetDateTime updatedAt;

    /** SITE-025: 사이트 메타 수정 (`name`/`address`/`contactNumber`만, site_code 불변). */
    public void updateMeta(String name, String address, String contactNumber) {
        if (name != null && !name.isBlank()) this.name = name;
        if (address != null && !address.isBlank()) this.address = address;
        if (contactNumber != null && !contactNumber.isBlank()) this.contactNumber = contactNumber;
    }
}
