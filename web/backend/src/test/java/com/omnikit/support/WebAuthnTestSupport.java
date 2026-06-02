package com.omnikit.support;

import com.yubico.webauthn.RelyingParty;
import com.yubico.webauthn.data.ByteArray;
import java.nio.charset.StandardCharsets;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

/**
 * RelyingParty is mocked for integration tests that focus on Omni-Kit state transitions.
 * Scenario-specific WebAuthn stubbing belongs in each concrete test class.
 */
public abstract class WebAuthnTestSupport extends AbstractIntegrationTest {

    @MockitoBean
    protected RelyingParty relyingParty;

    protected ByteArray fakeBytes(String value) {
        return new ByteArray(value.getBytes(StandardCharsets.UTF_8));
    }
}
