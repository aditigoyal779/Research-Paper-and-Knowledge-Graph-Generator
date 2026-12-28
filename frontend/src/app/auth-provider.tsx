"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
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

type SessionTokenResponse = {
  access_token: string;
  user: UserProfile;
};

export type ColorTheme = "light" | "dark";
const themeListeners = new Set<() => void>();
let currentTheme: ColorTheme = "light";

function getThemeSnapshot(): ColorTheme {
  if (typeof window === "undefined") return "light";
  const savedTheme = window.localStorage.getItem("researchgraph-theme");
  return savedTheme === "dark" || savedTheme === "light" ? savedTheme : currentTheme;
}

function subscribeToTheme(listener: () => void) {
  themeListeners.add(listener);
  const handleStorage = (event: StorageEvent) => {
    if (event.key !== "researchgraph-theme") return;
    currentTheme = event.newValue === "dark" ? "dark" : "light";
    themeListeners.forEach(notify => notify());
  };
  window.addEventListener("storage", handleStorage);
  return () => {
    themeListeners.delete(listener);
    window.removeEventListener("storage", handleStorage);
  };
}

function updateTheme(theme: ColorTheme) {
  currentTheme = theme;
  window.localStorage.setItem("researchgraph-theme", theme);
  document.documentElement.dataset.theme = theme;
  themeListeners.forEach(listener => listener());
}

function getServerThemeSnapshot(): ColorTheme {
  return "light";
}

type AuthContextValue = {
  accessToken: string;
  user: UserProfile | null;
  isInitializing: boolean;
  sessionError: string;
  theme: ColorTheme;
  toggleTheme: () => void;
  apiRequest: (path: string, init?: RequestInit) => Promise<Response>;
  signIn: (email: string, password: string, tenantSlug?: string) => Promise<void>;
  signOut: () => Promise<string>;
};

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";
const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [accessToken, setAccessToken] = useState("");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);
  const [sessionError, setSessionError] = useState("");
  const theme = useSyncExternalStore(
    subscribeToTheme,
    getThemeSnapshot,
    getServerThemeSnapshot,
  );
  const refreshInFlight = useRef<Promise<SessionTokenResponse | null> | null>(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const toggleTheme = useCallback(() => {
    updateTheme(getThemeSnapshot() === "light" ? "dark" : "light");
  }, []);

  const renewAccessToken = useCallback(async () => {
    if (!refreshInFlight.current) {
      refreshInFlight.current = fetch(`${API}/auth/session/refresh`, {
        method: "POST",
        credentials: "include",
      }).then(async response => {
        if (!response.ok) return null;
        const tokens = await response.json() as SessionTokenResponse;
        setAccessToken(tokens.access_token);
        setUser(tokens.user);
        return tokens;
      }).finally(() => {
        refreshInFlight.current = null;
      });
    }
    return refreshInFlight.current;
  }, []);

  useEffect(() => {
    let active = true;
    void renewAccessToken().catch(() => {
      if (active) setSessionError("Could not restore your session. Please sign in again.");
    }).finally(() => {
      if (active) setIsInitializing(false);
    });
    return () => {
      active = false;
    };
  }, [renewAccessToken]);

  const apiRequest = useCallback(async (path: string, init: RequestInit = {}) => {
    const send = (token: string) => {
      const headers = new Headers(init.headers);
      if (token) headers.set("Authorization", `Bearer ${token}`);
      return fetch(`${API}${path}`, { ...init, credentials: "include", headers });
    };
    let response = await send(accessToken);
    if (response.status === 401 && !path.startsWith("/auth/")) {
      const tokens = await renewAccessToken();
      if (tokens) response = await send(tokens.access_token);
    }
    if (response.status === 401 && accessToken) {
      setAccessToken("");
      setUser(null);
    }
    return response;
  }, [accessToken, renewAccessToken]);

  const signIn = useCallback(async (email: string, password: string, tenantSlug = "") => {
    const response = await fetch(`${API}/auth/session/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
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
    setSessionError("");
  }, []);

  const signOut = useCallback(async () => {
    let resultMessage = "Signed out.";
    try {
      const response = await apiRequest("/auth/session/logout", { method: "POST" });
      if (!response.ok && response.status !== 401) {
        resultMessage = "Signed out locally, but server-side session revocation was not confirmed.";
      }
    } catch {
      resultMessage = "Signed out locally, but server-side session revocation could not be reached.";
    } finally {
      setAccessToken("");
      setUser(null);
    }
    return resultMessage;
  }, [apiRequest]);

  return (
    <AuthContext.Provider
      value={{ accessToken, user, isInitializing, sessionError, theme, toggleTheme, apiRequest, signIn, signOut }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider.");
  return context;
}
