package org.keycloak.authorization.protection.permission;

import java.lang.reflect.Field;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;

import org.keycloak.authorization.AuthorizationProvider;
import org.keycloak.authorization.common.KeycloakIdentity;
import org.keycloak.authorization.model.PermissionTicket;
import org.keycloak.authorization.model.ResourceServer;
import org.keycloak.authorization.store.PermissionTicketStore;
import org.keycloak.authorization.store.ScopeStore;
import org.keycloak.authorization.store.StoreFactory;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.UserProvider;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

public class PermissionTicketServiceAgent146Test {
    static final String ATTACKER = "attacker-ZZAGENT146";
    static final String VICTIM = "victim-ZZAGENT146";
    static final String VICTIM_REQ = "victim-requester-ZZAGENT146";

    Map<PermissionTicket.FilterOption, String> capturedFind;
    Map<PermissionTicket.FilterOption, String> capturedCount;
    PermissionTicketService service;
    KeycloakIdentity identity;
    StoreFactory storeFactory;

    static Object defaultValue(Class<?> t) {
        if (!t.isPrimitive()) return null;
        if (t == boolean.class) return false;
        if (t == long.class) return 0L;
        if (t == int.class) return 0;
        if (t == double.class) return 0d;
        if (t == float.class) return 0f;
        if (t == short.class) return (short) 0;
        if (t == byte.class) return (byte) 0;
        if (t == char.class) return (char) 0;
        return null;
    }

    @SuppressWarnings("unchecked")
    static <T> T proxy(Class<T> iface, InvocationHandler h) {
        return (T) Proxy.newProxyInstance(PermissionTicketServiceAgent146Test.class.getClassLoader(), new Class<?>[]{iface}, h);
    }

    static KeycloakIdentity nonRsIdentity(String id) throws Exception {
        Class<?> unsafeCls = Class.forName("sun.misc.Unsafe");
        Field f = unsafeCls.getDeclaredField("theUnsafe");
        f.setAccessible(true);
        Object unsafe = f.get(null);
        Object inst = unsafeCls.getMethod("allocateInstance", Class.class).invoke(unsafe, KeycloakIdentity.class);
        Method offsetM = unsafeCls.getMethod("objectFieldOffset", Field.class);
        long idOff = (Long) offsetM.invoke(unsafe, KeycloakIdentity.class.getDeclaredField("id"));
        long rsOff = (Long) offsetM.invoke(unsafe, KeycloakIdentity.class.getDeclaredField("resourceServer"));
        unsafeCls.getMethod("putObject", Object.class, long.class, Object.class).invoke(unsafe, inst, idOff, id);
        unsafeCls.getMethod("putBoolean", Object.class, long.class, boolean.class).invoke(unsafe, inst, rsOff, false);
        return (KeycloakIdentity) inst;
    }

    @BeforeEach
    void setUp() throws Exception {
        UserProvider users = proxy(UserProvider.class, (p, m, a) -> defaultValue(m.getReturnType()));
        RealmModel realm = proxy(RealmModel.class, (p, m, a) -> defaultValue(m.getReturnType()));
        KeycloakSession session = proxy(KeycloakSession.class, (p, m, a) -> {
            if (m.getName().equals("users")) return users;
            return defaultValue(m.getReturnType());
        });
        ScopeStore scopes = proxy(ScopeStore.class, (p, m, a) -> defaultValue(m.getReturnType()));
        PermissionTicketStore tickets = proxy(PermissionTicketStore.class, (p, m, a) -> {
            if (m.getName().equals("find") && a != null && a.length == 4 && a[1] instanceof Map) {
                capturedFind = new EnumMap<>(PermissionTicket.FilterOption.class);
                capturedFind.putAll((Map<PermissionTicket.FilterOption, String>) a[1]);
                return List.of();
            }
            if (m.getName().equals("count") && a != null && a.length == 2 && a[1] instanceof Map) {
                capturedCount = new EnumMap<>(PermissionTicket.FilterOption.class);
                capturedCount.putAll((Map<PermissionTicket.FilterOption, String>) a[1]);
                return 0L;
            }
            return defaultValue(m.getReturnType());
        });
        storeFactory = proxy(StoreFactory.class, (p, m, a) -> {
            if (m.getName().equals("getPermissionTicketStore")) return tickets;
            if (m.getName().equals("getScopeStore")) return scopes;
            return defaultValue(m.getReturnType());
        });
        AuthorizationProvider auth = new AuthorizationProvider(session, realm, null);
        Field sf = AuthorizationProvider.class.getDeclaredField("storeFactory");
        sf.setAccessible(true);
        sf.set(auth, storeFactory);
        ResourceServer rs = proxy(ResourceServer.class, (p, m, a) -> defaultValue(m.getReturnType()));
        identity = nonRsIdentity(ATTACKER);
        service = new PermissionTicketService(identity, rs, auth);
    }

    @Test
    void identityIsNonResourceServerAttacker() {
        assertFalse(identity.isResourceServer());
        assertEquals(ATTACKER, identity.getId());
        System.out.println("ZZAGENT146 identity nonRS attacker=" + ATTACKER);
    }

    @Test
    void findHonorsOtherOwnerFilter() {
        service.find(null, null, VICTIM, null, null, false, 0, 10);
        System.out.println("ZZAGENT146 find captured=" + capturedFind);
        System.out.println("ZZAGENT146 ticket_list_owner_forced_to_caller=no other_owner_filter_honored=yes");
        assertEquals(VICTIM, capturedFind.get(PermissionTicket.FilterOption.OWNER));
        assertFalse(ATTACKER.equals(capturedFind.get(PermissionTicket.FilterOption.OWNER)));
    }

    @Test
    void countHonorsOtherOwnerAndRequester() {
        service.getPermissionCount(null, null, VICTIM, VICTIM_REQ, null, null);
        System.out.println("ZZAGENT146 count captured=" + capturedCount);
        assertEquals(VICTIM, capturedCount.get(PermissionTicket.FilterOption.OWNER));
        assertEquals(VICTIM_REQ, capturedCount.get(PermissionTicket.FilterOption.REQUESTER));
    }

    @Test
    void findNoOwnerFilterEnumeratesAll() {
        service.find(null, null, null, null, null, false, 0, 10);
        System.out.println("ZZAGENT146 no-filter captured=" + capturedFind);
        assertFalse(capturedFind.containsKey(PermissionTicket.FilterOption.OWNER));
    }

    @Test
    @SuppressWarnings("unchecked")
    void getFiltersReflectionHonorsOtherOwner() throws Exception {
        Method m = PermissionTicketService.class.getDeclaredMethod("getFilters", StoreFactory.class, String.class, String.class, String.class, String.class, Boolean.class);
        m.setAccessible(true);
        Map<PermissionTicket.FilterOption, String> filters = (Map<PermissionTicket.FilterOption, String>) m.invoke(service, storeFactory, null, null, VICTIM, null, null);
        System.out.println("ZZAGENT146 getFilters captured=" + filters);
        assertEquals(VICTIM, filters.get(PermissionTicket.FilterOption.OWNER));
        assertTrue(!ATTACKER.equals(filters.get(PermissionTicket.FilterOption.OWNER)));
    }
}
