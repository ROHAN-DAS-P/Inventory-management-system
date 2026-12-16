"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, tokenStore, type Tokens } from "./api";
import type { Me, Role } from "./types";

const RANK: Record<Role, number> = { STAFF: 1, MANAGER: 2, ADMIN: 3 };

interface AuthState {
  user: Me | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (data: SignupData) => Promise<void>;
  acceptInvite: (data: AcceptInviteData) => Promise<void>;
  logout: () => void;
  reload: () => Promise<void>;
  /** True if the current user has at least the given role. */
  can: (min: Role) => boolean;
}

export interface SignupData {
  company_name: string;
  email: string;
  password: string;
  first_name?: string;
  last_name?: string;
}

export interface AcceptInviteData {
  token: string;
  password: string;
  first_name?: string;
  last_name?: string;
}

type AuthResponse = Tokens & { user: Me };

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    if (!tokenStore.access && !tokenStore.refresh) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      setUser(await api.get<Me>("/auth/me/"));
    } catch {
      tokenStore.clear();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
    const onLogout = () => setUser(null);
    window.addEventListener("auth:logout", onLogout);
    return () => window.removeEventListener("auth:logout", onLogout);
  }, [reload]);

  const handleAuth = (res: AuthResponse) => {
    tokenStore.set(res);
    setUser(res.user);
  };

  const value: AuthState = {
    user,
    loading,
    login: async (email, password) =>
      handleAuth(await api.public<AuthResponse>("/auth/login/", { email, password })),
    signup: async (data) => handleAuth(await api.public<AuthResponse>("/auth/signup/", data)),
    acceptInvite: async (data) =>
      handleAuth(await api.public<AuthResponse>("/auth/accept-invite/", data)),
    logout: () => {
      tokenStore.clear();
      setUser(null);
    },
    reload,
    can: (min) => !!user && RANK[user.role] >= RANK[min],
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
