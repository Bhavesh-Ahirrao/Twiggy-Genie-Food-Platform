"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { ApiError, api, getStoredToken, setStoredToken } from "@/lib/api";
import type { Cart, UserProfile, UserSummary } from "@/lib/types";

interface AppContextValue {
  user: UserSummary | null;
  profile: UserProfile | null;
  cart: Cart | null;
  loadingAuth: boolean;
  sessionMessage: string | null;
  clearSessionMessage: () => void;
  setSessionFromToken: (token: string, user?: UserSummary) => Promise<void>;
  refreshProfile: () => Promise<void>;
  refreshCart: () => Promise<Cart | null>;
  setCartDirect: (cart: Cart | null) => void;
  logout: () => Promise<void>;
  handleAuthError: (err: unknown) => boolean;
}

const AppContext = createContext<AppContextValue | undefined>(undefined);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserSummary | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [loadingAuth, setLoadingAuth] = useState(true);
  const [sessionMessage, setSessionMessage] = useState<string | null>(null);

  const clearSessionState = useCallback((message?: string) => {
    setStoredToken(null);
    setUser(null);
    setProfile(null);
    setCart(null);
    if (message) setSessionMessage(message);
  }, []);

  const handleAuthError = useCallback(
    (err: unknown): boolean => {
      if (err instanceof ApiError && err.status === 401) {
        clearSessionState(err.message || "Your session has expired. Please log in again.");
        return true;
      }
      return false;
    },
    [clearSessionState]
  );

  const refreshProfile = useCallback(async () => {
    const token = getStoredToken();
    if (!token) return;
    try {
      const p = await api.getProfile();
      setProfile(p);
    } catch (err) {
      handleAuthError(err);
    }
  }, [handleAuthError]);

  const refreshCart = useCallback(async (): Promise<Cart | null> => {
    const token = getStoredToken();
    if (!token) {
      setCart(null);
      return null;
    }
    try {
      const c = await api.getCart();
      setCart(c);
      return c;
    } catch (err) {
      handleAuthError(err);
      return null;
    }
  }, [handleAuthError]);

  const setSessionFromToken = useCallback(
    async (token: string, initialUser?: UserSummary) => {
      setStoredToken(token);
      setSessionMessage(null);
      if (initialUser) setUser(initialUser);
      const [me, prof, currentCart] = await Promise.all([
        initialUser ? Promise.resolve(initialUser) : api.getMe(),
        api.getProfile(),
        api.getCart(),
      ]);
      setUser(me);
      setProfile(prof);
      setCart(currentCart);
    },
    []
  );

  const logout = useCallback(async () => {
    try {
      if (getStoredToken()) {
        await api.logout();
      }
    } catch {
      // Clear local session even if server already revoked token
    } finally {
      clearSessionState();
    }
  }, [clearSessionState]);

  useEffect(() => {
    let active = true;
    const boot = async () => {
      const token = getStoredToken();
      if (!token) {
        if (active) setLoadingAuth(false);
        return;
      }
      try {
        const [me, prof, currentCart] = await Promise.all([
          api.getMe(),
          api.getProfile(),
          api.getCart(),
        ]);
        if (!active) return;
        setUser(me);
        setProfile(prof);
        setCart(currentCart);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) {
          clearSessionState("Your previous session expired. Please sign in again.");
        }
      } finally {
        if (active) setLoadingAuth(false);
      }
    };
    void boot();
    return () => {
      active = false;
    };
  }, [clearSessionState]);

  const value = useMemo<AppContextValue>(
    () => ({
      user,
      profile,
      cart,
      loadingAuth,
      sessionMessage,
      clearSessionMessage: () => setSessionMessage(null),
      setSessionFromToken,
      refreshProfile,
      refreshCart,
      setCartDirect: setCart,
      logout,
      handleAuthError,
    }),
    [
      user,
      profile,
      cart,
      loadingAuth,
      sessionMessage,
      setSessionFromToken,
      refreshProfile,
      refreshCart,
      logout,
      handleAuthError,
    ]
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) {
    throw new Error("useApp must be used inside <AppProvider>");
  }
  return ctx;
}
