"use client";

import {
  createContext,
  useCallback,
  useContext,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type UserProfile = {
  id: number;
  email: string;
  tenant_id: number;
  tenant_name: string;
  tenant_slug: string;
  role: string;
};

type TokenResponse = {
  access_token: string;
  refresh_token: string;
};

type AuthContextValue = {
  accessToken: string;
  user: UserProfile | null;
  apiRequest: (path: string, init?: RequestInit) => Promise<Response>;
  signIn: (email: string, password: string, tenantSlug?: string) => Promise<void>;
  signOut: () => Promise<string>;
};

const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1";
const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [accessToken, setAccessToken] = useState("");
  const [user, setUser] = useState<UserProfile | null>(null);
  const refreshTokenRef = useRef("");
  const refreshInFlight = useRef<Promise<TokenResponse | null> | null>(null);

  const renewAccessToken = useCallback(async () => {
    if (!refreshTokenRef.current) return null;
    if (!refreshInFlight.current) {
      refreshInFlight.current = fetch(`${API}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshTokenRef.current }),
      }).then(async response => {
        if (!response.ok) return null;
        const tokens = await response.json() as TokenResponse;
        refreshTokenRef.current = tokens.refresh_token;
        setAccessToken(tokens.access_token);
        return tokens;
      }).finally(() => {
        refreshInFlight.current = null;
      });
    }
    return refreshInFlight.current;
  }, []);

  const apiRequest = useCallback(async (path: string, init: RequestInit = {}) => {
    const send = (token: string) => {
      const headers = new Headers(init.headers);
      if (token) headers.set("Authorization", `Bearer ${token}`);
      return fetch(`${API}${path}`, { ...init, headers });
    };
    let response = await send(accessToken);
    if (response.status === 401 && !path.startsWith("/auth/")) {
      const tokens = await renewAccessToken();
      if (tokens) response = await send(tokens.access_token);
    }
    if (response.status === 401 && accessToken) {
      refreshTokenRef.current = "";
      setAccessToken("");
      setUser(null);
    }
    return response;
  }, [accessToken, renewAccessToken]);

  const signIn = useCallback(async (email: string, password: string, tenantSlug = "") => {
    const response = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email,
        password,
        ...(tenantSlug.trim() ? { tenant_slug: tenantSlug.trim() } : {}),
      }),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || "Sign-in failed.");
    setUser(body.user as UserProfile);
    setAccessToken(body.access_token as string);
    refreshTokenRef.current = body.refresh_token as string;
  }, []);

  const signOut = useCallback(async () => {
    let resultMessage = "Signed out.";
    try {
      const response = await apiRequest("/auth/logout", { method: "POST" });
      if (!response.ok && response.status !== 401) {
        resultMessage = "Signed out locally, but server-side session revocation was not confirmed.";
      }
    } catch {
      resultMessage = "Signed out locally, but server-side session revocation could not be reached.";
    } finally {
      refreshTokenRef.current = "";
      setAccessToken("");
      setUser(null);
    }
    return resultMessage;
  }, [apiRequest]);

  return (
    <AuthContext.Provider value={{ accessToken, user, apiRequest, signIn, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider.");
  return context;
}
