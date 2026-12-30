import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { authApi } from '@/api/auth';
import {
  setAccessToken,
  setSessionRefreshHandler,
  setUnauthorizedHandler,
} from '@/api/client';
import type { LoginRequest, MemberRole, RegisterRequest, TokenResponse, User } from '@/types/auth';

interface AuthState {
  user: User | null;
  organizationId: string | null;
  role: MemberRole | null;
  isAuthenticated: boolean;
  isDemo: boolean;
  isInternalOperator: boolean;
  isLoading: boolean;
  /** Hold auth-route navigation until the current logout cookie response settles. */
  isSigningOut: boolean;
  /** Login + persist token. Returns the resolved user. */
  login: (data: LoginRequest) => Promise<User>;
  /** Demo login + persist token. Returns the resolved demo user. */
  demoLogin: () => Promise<User>;
  /** Register + persist token. */
  register: (data: RegisterRequest) => Promise<User>;
  /** Clear token + server-side refresh cookie. */
  logout: () => Promise<void>;
  /** Refetch /auth/me using the current token. */
  refresh: () => Promise<void>;
  /** Explicitly rotate into another workspace; never retain old workspace UI. */
  switchOrganization: (organizationId: string) => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [organizationId, setOrganizationId] = useState<string | null>(null);
  const [role, setRole] = useState<MemberRole | null>(null);
  const [isDemo, setIsDemo] = useState(false);
  const [isInternalOperator, setIsInternalOperator] = useState(false);
  // Start loading — we need to attempt a silent refresh before we know
  // whether the user is authenticated.
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isSigningOut, setIsSigningOut] = useState(false);
  const logoutOperation = useRef<number | null>(null);
  const authOperation = useRef(0);
  const authenticatedIdentity = useRef<Pick<TokenResponse, 'user_id' | 'organization_id' | 'role'> | null>(null);
  // Older /auth/me responses cannot restore a grant revoked by token rotation.
  const authorizationRevision = useRef(0);
  const refreshedOperator = useRef(false);

  const reset = useCallback(() => {
    logoutOperation.current = null;
    setIsSigningOut(false);
    authOperation.current += 1;
    authorizationRevision.current += 1;
    refreshedOperator.current = false;
    authenticatedIdentity.current = null;
    setAccessToken(null);
    setUser(null);
    setOrganizationId(null);
    setRole(null);
    setIsDemo(false);
    setIsInternalOperator(false);
    setIsLoading(false);
  }, []);

  const hydrate = useCallback(async () => {
    if (logoutOperation.current !== null) return;
    const operation = ++authOperation.current;
    const revision = authorizationRevision.current;
    try {
      const me = await authApi.me();
      if (operation !== authOperation.current) return;
      authenticatedIdentity.current = { user_id: me.user.id, organization_id: me.organization_id, role: me.role };
      setUser(me.user);
      setOrganizationId(me.organization_id);
      setRole(me.role);
      setIsDemo(me.is_demo === true);
      setIsInternalOperator(me.is_internal_operator === true && me.is_demo !== true
        && (revision === authorizationRevision.current || refreshedOperator.current));
    } catch {
      // /auth/me failed even after the client tried a silent refresh.
      // We're really logged out.
      if (operation === authOperation.current) reset();
    } finally {
      if (operation === authOperation.current) setIsLoading(false);
    }
  }, [reset]);

  useEffect(() => {
    setSessionRefreshHandler(response => {
      if (logoutOperation.current !== null) return false;
      const identity = authenticatedIdentity.current;
      // Refresh cookies are shared across tabs; never rotate into another scope.
      if (identity && (response.user_id !== identity.user_id
        || response.organization_id !== identity.organization_id || response.role !== identity.role)) {
        reset();
        return false;
      }
      authorizationRevision.current += 1;
      refreshedOperator.current = response.is_internal_operator === true && response.is_demo !== true;
      setIsInternalOperator(refreshedOperator.current);
      return true;
    });
    return () => setSessionRefreshHandler(null);
  }, [reset]);

  // The client can silently refresh the initial /auth/me request on 401.
  useEffect(() => {
    hydrate();
    return () => { authOperation.current += 1; };
  }, [hydrate]);

  // Wire client-level terminal 401 → reset auth state.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      // Local grants are already retired; keep navigation blocked until logout settles.
      if (logoutOperation.current !== null) return;
      reset();
    });
    return () => setUnauthorizedHandler(null);
  }, [reset]);

  const refresh = hydrate;

  const authenticate = useCallback(
    async (request: () => Promise<TokenResponse>) => {
      // Invalidate old requests before starting an explicit identity change.
      reset();
      const operation = authOperation.current;
      const assertCurrent = () => {
        if (operation !== authOperation.current) {
          throw new Error('Authentication attempt was superseded. Please try again.');
        }
      };
      try {
        const res = await request();
        assertCurrent();
        setAccessToken(res.access_token);
        const revision = authorizationRevision.current;
        const me = await authApi.me();
        assertCurrent();
        authenticatedIdentity.current = { user_id: me.user.id, organization_id: me.organization_id, role: me.role };
        setUser(me.user);
        setOrganizationId(me.organization_id);
        setRole(me.role);
        setIsDemo(me.is_demo === true);
        setIsInternalOperator(me.is_internal_operator === true && me.is_demo !== true
          && (revision === authorizationRevision.current || refreshedOperator.current));
        return me.user;
      } catch (error) {
        if (operation === authOperation.current) reset();
        throw error;
      }
    },
    [reset],
  );

  const login = useCallback(
    (data: LoginRequest) => authenticate(() => authApi.login(data)),
    [authenticate],
  );

  const register = useCallback(
    (data: RegisterRequest) => authenticate(() => authApi.register(data)),
    [authenticate],
  );

  const demoLogin = useCallback(() => authenticate(() => authApi.demo()), [authenticate]);

  const switchOrganization = useCallback(async (target: string) => {
    if (!user || isDemo || !target) throw new Error('Sign in to a private workspace first.');
    const expectedUser = user.id;
    const operation = ++authOperation.current;
    setIsLoading(true);
    try {
      // Dispatch with the existing credential. Resetting first would retire the
      // request session and discard even a successful membership-checked switch.
      const response = await authApi.switchOrg(target);
      if (operation !== authOperation.current) throw new Error('Workspace switch was superseded.');
      if (response.user_id !== expectedUser || response.organization_id !== target || response.is_demo === true) {
        throw new Error('Workspace switch returned an unexpected identity.');
      }
      authorizationRevision.current += 1;
      authenticatedIdentity.current = null;
      setAccessToken(response.access_token);
      const me = await authApi.me();
      if (operation !== authOperation.current) throw new Error('Workspace switch was superseded.');
      if (me.user.id !== expectedUser || me.organization_id !== target || me.role !== response.role || me.is_demo === true) {
        throw new Error('Workspace membership could not be confirmed.');
      }
      authenticatedIdentity.current = { user_id: expectedUser, organization_id: target, role: me.role };
      setUser(me.user);
      setOrganizationId(target);
      setRole(me.role);
      setIsDemo(false);
      refreshedOperator.current = me.is_internal_operator === true;
      setIsInternalOperator(refreshedOperator.current);
    } catch (error) {
      if (operation === authOperation.current) reset();
      throw error;
    } finally {
      if (operation === authOperation.current) setIsLoading(false);
    }
  }, [user, isDemo, reset]);

  const logout = useCallback(async () => {
    let operation: number | undefined;
    try {
      // Dispatch with the current credential, then immediately retire it locally.
      let pending: Promise<void>;
      try {
        pending = authApi.logout();
      } finally {
        reset();
        operation = authOperation.current;
        logoutOperation.current = operation;
        setIsSigningOut(true);
      }
      await pending;
    } catch {
      // Network error on logout is fine — we still clear local state.
    } finally {
      // An older response cannot release a newer logout routing barrier.
      if (operation === authOperation.current && logoutOperation.current === operation) {
        logoutOperation.current = null;
        setIsSigningOut(false);
      }
    }
  }, [reset]);

  const value = useMemo<AuthState>(
    () => ({
      user,
      organizationId,
      role,
      isAuthenticated: user !== null,
      isDemo,
      isInternalOperator,
      isLoading,
      isSigningOut,
      login,
      demoLogin,
      register,
      logout,
      refresh,
      switchOrganization,
    }),
    [user, organizationId, role, isDemo, isInternalOperator, demoLogin, isLoading, isSigningOut, login, register, logout, refresh, switchOrganization],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside <AuthProvider>');
  }
  return ctx;
}
