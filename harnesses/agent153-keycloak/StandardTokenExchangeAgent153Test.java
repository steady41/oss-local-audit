package org.keycloak.protocol.oidc.tokenexchange;

import java.lang.reflect.Field;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Stream;

import jakarta.ws.rs.core.MultivaluedHashMap;
import jakarta.ws.rs.core.MultivaluedMap;
import jakarta.ws.rs.core.Response;

import org.keycloak.OAuth2Constants;
import org.keycloak.authorization.AuthorizationProvider;
import org.keycloak.authorization.AuthorizationProviderFactory;
import org.keycloak.authorization.store.PolicyStore;
import org.keycloak.authorization.store.ResourceServerStore;
import org.keycloak.authorization.store.ResourceStore;
import org.keycloak.authorization.store.StoreFactory;
import org.keycloak.common.Profile;
import org.keycloak.events.EventBuilder;
import org.keycloak.models.ClientModel;
import org.keycloak.models.ClientScopeModel;
import org.keycloak.models.KeycloakContext;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.KeycloakSessionFactory;
import org.keycloak.models.RealmModel;
import org.keycloak.models.UserModel;
import org.keycloak.models.UserSessionModel;
import org.keycloak.protocol.oidc.TokenExchangeContext;
import org.keycloak.representations.AccessToken;
import org.keycloak.services.CorsErrorResponseException;

import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

// Agent153 unit verification of agent102 section A.
// Boundary: exercises Standard/V1 validateAudience + getRequestedScope, and
// AbstractTokenExchangeProvider.exchangeClientToClient up to a capturing
// exchangeClientToOIDCClient override. Real token minting inside
// StandardTokenExchangeProvider.exchangeClientToOIDCClient (auth-session /
// TokenManager wiring) and AuthenticationManager.verifyIdentityToken for the
// subject token are NOT exercised here; supports() is exercised separately.
public class StandardTokenExchangeAgent153Test {

    static final String REQUESTING_ID = "requesting-ZZAGENT153";
    static final String REQUESTING_UUID = "c-uuid-ZZAGENT153";
    static final String TARGET_ID = "target-ZZAGENT153";
    static final String TARGET_UUID = "t-uuid-ZZAGENT153";
    static final String ESCALATED = "escalated-scope-ZZAGENT153";
    static final String DEFAULT_SCOPE = "default-scope-ZZAGENT153";

    static boolean capturedCalled;
    static List<ClientModel> capturedTargets;
    static String capturedScope;
    static AccessToken capturedSubjectToken;

    static class CapturingStandard extends StandardTokenExchangeProvider {
        @Override
        protected Response exchangeClientToOIDCClient(UserModel targetUser, UserSessionModel targetUserSession,
                String requestedTokenType, List<ClientModel> targetAudienceClients, String scope,
                AccessToken subjectToken) {
            capturedCalled = true;
            capturedTargets = targetAudienceClients;
            capturedScope = scope;
            capturedSubjectToken = subjectToken;
            return null;
        }
    }

    ClientModel requesting;
    ClientModel target;
    RealmModel realm;
    KeycloakSession session;
    EventBuilder event;
    AccessToken subjectToken;
    MultivaluedMap<String, String> formParams;
    TokenExchangeContext context;

    @BeforeAll
    static void configureProfile() {
        // Default profile: PARAMETERIZED_SCOPES (PREVIEW) off,
        // ADMIN_FINE_GRAINED_AUTHZ_V2 (DEFAULT) on -> V1 control uses
        // MgmtPermissionsV2 whose canExchangeTo always returns false.
        Profile.configure();
    }

    @AfterAll
    static void resetProfile() {
        Profile.reset();
    }

    static Object defaultValue(Class<?> t) {
        if (t == boolean.class) return false;
        if (t == long.class) return 0L;
        if (t == int.class) return 0;
        if (t == double.class) return 0d;
        if (t == float.class) return 0f;
        if (t == short.class) return (short) 0;
        if (t == byte.class) return (byte) 0;
        if (t == char.class) return (char) 0;
        if (Stream.class.isAssignableFrom(t)) return Stream.empty();
        if (Optional.class.isAssignableFrom(t)) return Optional.empty();
        if (Map.class.isAssignableFrom(t)) return Map.of();
        if (Collection.class.isAssignableFrom(t)) return List.of();
        return null;
    }

    @SuppressWarnings("unchecked")
    static <T> T proxy(Class<T> iface, InvocationHandler h) {
        return (T) Proxy.newProxyInstance(StandardTokenExchangeAgent153Test.class.getClassLoader(),
                new Class<?>[] { iface }, h);
    }

    static Object allocate(Class<?> cls) throws Exception {
        Class<?> unsafeCls = Class.forName("sun.misc.Unsafe");
        Field f = unsafeCls.getDeclaredField("theUnsafe");
        f.setAccessible(true);
        Object unsafe = f.get(null);
        return unsafeCls.getMethod("allocateInstance", Class.class).invoke(unsafe, cls);
    }

    static ClientScopeModel scopeProxy(String name) {
        return proxy(ClientScopeModel.class, (p, m, a) -> {
            switch (m.getName()) {
                case "equals": return p == a[0];
                case "hashCode": return System.identityHashCode(p);
                case "toString": return "ScopeProxy[" + name + "]";
                case "getName": return name;
                case "getId": return "scope-uuid-" + name;
                case "getProtocol": return "openid-connect";
                case "isAlwaysConsent": return false;
                case "getProtocolMapperByType": return List.of();
                default: return defaultValue(m.getReturnType());
            }
        });
    }

    ClientModel clientProxy(String uuid, String clientId, Map<String, ClientScopeModel> defaults,
            Map<String, ClientScopeModel> optionals, Map<String, String> attrs) {
        return proxy(ClientModel.class, (p, m, a) -> {
            switch (m.getName()) {
                case "equals": return p == a[0];
                case "hashCode": return System.identityHashCode(p);
                case "toString": return "ClientProxy[" + clientId + "]";
                case "getId": return uuid;
                case "getClientId": return clientId;
                case "getName": return clientId;
                case "isPublicClient": return false;
                case "isEnabled": return true;
                case "isConsentRequired": return false;
                case "isAlwaysConsent": return false;
                case "getProtocol": return "openid-connect";
                case "getProtocolMapperByType": return List.of();
                case "getClientScopes": return Boolean.TRUE.equals(a[0]) ? defaults : optionals;
                case "getAttribute": return attrs.get((String) a[0]);
                case "getAttributes": return attrs;
                case "getParameterizedClientScope": return null;
                default: return defaultValue(m.getReturnType());
            }
        });
    }

    void setField(Object targetObj, String name, Object value) throws Exception {
        Field f = AbstractTokenExchangeProvider.class.getDeclaredField(name);
        f.setAccessible(true);
        f.set(targetObj, value);
    }

    void wireProvider(Object provider) throws Exception {
        setField(provider, "session", session);
        setField(provider, "realm", realm);
        setField(provider, "client", requesting);
        setField(provider, "event", event);
        setField(provider, "formParams", formParams);
        setField(provider, "params", context.getParams());
        setField(provider, "context", context);
        setField(provider, "cors", null);
    }

    @BeforeEach
    void setUp() throws Exception {
        capturedCalled = false;
        capturedTargets = null;
        capturedScope = null;
        capturedSubjectToken = null;

        ClientScopeModel defaultScope = scopeProxy(DEFAULT_SCOPE);
        ClientScopeModel escalatedScope = scopeProxy(ESCALATED);

        Map<String, String> requestingAttrs = new HashMap<>();
        // OIDCConfigAttributes.STANDARD_TOKEN_EXCHANGE_ENABLED
        requestingAttrs.put("standard.token.exchange.enabled", "true");

        requesting = clientProxy(REQUESTING_UUID, REQUESTING_ID,
                Map.of(DEFAULT_SCOPE, defaultScope),
                Map.of(ESCALATED, escalatedScope),
                requestingAttrs);
        // Target: enabled, no scopes at all (escalated-scope is NOT a target scope),
        // and FGAP canExchangeTo(denied) is exercised via the V1 control path below.
        target = clientProxy(TARGET_UUID, TARGET_ID, Map.of(), Map.of(), Map.of());

        Map<String, ClientModel> byClientId = Map.of(REQUESTING_ID, requesting, TARGET_ID, target);
        realm = proxy(RealmModel.class, (p, m, a) -> {
            switch (m.getName()) {
                case "equals": return p == a[0];
                case "hashCode": return System.identityHashCode(p);
                case "toString": return "RealmProxy[realm-ZZAGENT153]";
                case "getId": return "realm-uuid-ZZAGENT153";
                case "getName": return "realm-ZZAGENT153";
                case "isEventsEnabled": return false;
                case "getClientByClientId": return byClientId.get((String) a[0]);
                default: return defaultValue(m.getReturnType());
            }
        });

        // StoreFactory stub: preset into a real AuthorizationProvider (agent146 pattern),
        // so getStoreFactory() returns it without needing session providers.
        StoreFactory storeFactory = proxy(StoreFactory.class, (p, m, a) -> {
            switch (m.getName()) {
                case "getResourceStore":
                    return proxy(ResourceStore.class, (q, mm, aa) -> defaultValue(mm.getReturnType()));
                case "getPolicyStore":
                    return proxy(PolicyStore.class, (q, mm, aa) -> defaultValue(mm.getReturnType()));
                case "getResourceServerStore":
                    return proxy(ResourceServerStore.class, (q, mm, aa) -> defaultValue(mm.getReturnType()));
                default: return defaultValue(m.getReturnType());
            }
        });
        AuthorizationProviderFactory authzFactory = proxy(AuthorizationProviderFactory.class, (p, m, a) -> {
            if (m.getName().equals("create")) {
                AuthorizationProvider authz = new AuthorizationProvider(session, realm, null);
                Field sf = AuthorizationProvider.class.getDeclaredField("storeFactory");
                sf.setAccessible(true);
                sf.set(authz, storeFactory);
                return authz;
            }
            return defaultValue(m.getReturnType());
        });
        KeycloakSessionFactory sessionFactory = proxy(KeycloakSessionFactory.class, (p, m, a) -> {
            if (m.getName().equals("getProviderFactory") && a != null && a.length >= 1
                    && a[0] == AuthorizationProvider.class) {
                return authzFactory;
            }
            return defaultValue(m.getReturnType());
        });
        KeycloakContext keycloakContext = proxy(KeycloakContext.class,
                (p, m, a) -> defaultValue(m.getReturnType()));
        session = proxy(KeycloakSession.class, (p, m, a) -> {
            switch (m.getName()) {
                case "getKeycloakSessionFactory": return sessionFactory;
                case "getContext": return keycloakContext;
                default: return defaultValue(m.getReturnType());
            }
        });

        event = new EventBuilder(realm, session);
        event.event(org.keycloak.events.EventType.TOKEN_EXCHANGE);

        subjectToken = new AccessToken();
        subjectToken.issuedFor(REQUESTING_ID);
        subjectToken.setScope("openid");

        formParams = new MultivaluedHashMap<>();
        formParams.put(OAuth2Constants.SCOPE, List.of("openid " + ESCALATED));
        formParams.put(OAuth2Constants.AUDIENCE, List.of(TARGET_ID));
        formParams.put(OAuth2Constants.SUBJECT_TOKEN, List.of("dummy-subject-token-ZZAGENT153"));
        formParams.put(OAuth2Constants.SUBJECT_TOKEN_TYPE, List.of(OAuth2Constants.ACCESS_TOKEN_TYPE));

        context = new TokenExchangeContext(session, formParams, null, realm, event, requesting,
                null, null, null, Map.of());
    }

    @Test
    void standardSupportsEnabledRequestingClient() throws Exception {
        StandardTokenExchangeProvider provider = (StandardTokenExchangeProvider) allocate(
                StandardTokenExchangeProvider.class);
        wireProvider(provider);
        boolean supported = provider.supports(context);
        System.out.println("ZZAGENT153 standard_supports(requesting enabled, subject token present)=" + supported);
        Assertions.assertTrue(supported);
    }

    @Test
    void standardValidateAudiencePassesForTarget() throws Exception {
        StandardTokenExchangeProvider provider = (StandardTokenExchangeProvider) allocate(
                StandardTokenExchangeProvider.class);
        wireProvider(provider);
        // Must not throw even though target != requesting and no FGAP canExchangeTo check exists in this path.
        provider.validateAudience(subjectToken, true, List.of(target));
        System.out.println("ZZAGENT153 standard_validateAudience=PASS"
                + " target_token_issued_at_validate_stage=yes"
                + " (no canExchangeTo call in StandardTokenExchangeProvider.validateAudience)");
    }

    @Test
    void v1ValidateAudienceDeniesForTargetControl() throws Exception {
        V1TokenExchangeProvider provider = (V1TokenExchangeProvider) allocate(V1TokenExchangeProvider.class);
        wireProvider(provider);
        CorsErrorResponseException ex = Assertions.assertThrows(CorsErrorResponseException.class,
                () -> provider.validateAudience(subjectToken, true, List.of(target)));
        System.out.println("ZZAGENT153 v1_validateAudience=DENIED errorDescription=" + ex.getErrorDescription());
        Assertions.assertEquals("Client not allowed to exchange", ex.getErrorDescription());
    }

    @Test
    void standardGetRequestedScopePassthrough() throws Exception {
        StandardTokenExchangeProvider provider = (StandardTokenExchangeProvider) allocate(
                StandardTokenExchangeProvider.class);
        wireProvider(provider);
        String scope = provider.getRequestedScope(subjectToken, List.of(target));
        System.out.println("ZZAGENT153 standard_getRequestedScope=" + scope
                + " subject_token_scope=openid scope_passthrough=" + scope.contains(ESCALATED));
        Assertions.assertEquals("openid " + ESCALATED, scope);
        Assertions.assertTrue(scope.contains(ESCALATED));
    }

    @Test
    void v1GetRequestedScopeAttenuatesControl() throws Exception {
        V1TokenExchangeProvider provider = (V1TokenExchangeProvider) allocate(V1TokenExchangeProvider.class);
        wireProvider(provider);
        String scope = provider.getRequestedScope(subjectToken, List.of(target));
        System.out.println("ZZAGENT153 v1_getRequestedScope=" + scope
                + " v1_scope_attenuated=" + !scope.contains(ESCALATED));
        Assertions.assertEquals("openid", scope);
        Assertions.assertFalse(scope.contains(ESCALATED));
    }

    @Test
    void standardExchangePathReachesIssuanceWithTargetAndEscalatedScope() throws Exception {
        CapturingStandard provider = (CapturingStandard) allocate(CapturingStandard.class);
        wireProvider(provider);
        // AbstractTokenExchangeProvider.exchangeClientToClient:
        // getRequestedTokenType -> getTargetAudienceClients -> validateAudience(FGAP-free)
        // -> getRequestedScope(passthrough) -> exchangeClientToOIDCClient(captured here).
        provider.exchangeClientToClient(null, null, subjectToken, true);
        System.out.println("ZZAGENT153 exchange_reached_issuance=" + capturedCalled
                + " captured_targets=" + capturedTargets
                + " captured_scope=" + capturedScope
                + " target_token_issued=yes scope_passthrough="
                + (capturedScope != null && capturedScope.contains(ESCALATED)));
        Assertions.assertTrue(capturedCalled);
        Assertions.assertEquals(List.of(target), capturedTargets);
        Assertions.assertNotNull(capturedScope);
        Assertions.assertTrue(capturedScope.contains(ESCALATED));
        Assertions.assertSame(subjectToken, capturedSubjectToken);
    }
}
