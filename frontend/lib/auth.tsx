"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, ApiError, type Role, type User } from "@/lib/api";
import { Alert, Button, FullPageSpinner } from "@/components/ui/primitives";

interface AuthState {
  user: User | null;
  loading: boolean;
  /** Set when the server could not be reached (not when the user is simply signed out). */
  error: string | null;
  refresh: () => Promise<void>;
  setUser: (u: User | null) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setError(null);
    // Only 401 means "signed out". Anything else (5xx, network, timeout) is usually a sleeping or
    // restarting server, so retry for about a minute before reporting it.
    const delays = [2000, 4000, 8000, 15000, 30000];
    for (let attempt = 0; ; attempt++) {
      try {
        setUser(await api.me());
        break;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          setUser(null);
          break;
        }
        if (attempt >= delays.length) {
          setError("MediBot's server can't be reached right now.");
          break;
        }
        await new Promise((r) => setTimeout(r, delays[attempt]));
      }
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const logout = useCallback(async () => {
    await api.logout().catch(() => undefined);
    setUser(null);
  }, []);

  return <AuthContext.Provider value={{ user, loading, error, refresh, setUser, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

/** Client-side route guard. The API enforces every permission server-side regardless. */
export function RequireAuth({ roles, children }: { roles?: Role[]; children: React.ReactNode }) {
  const { user, loading, error, refresh } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (loading || error) return;
    if (!user) router.replace(`/login?next=${encodeURIComponent(pathname + window.location.search)}`);
    else if (roles && !roles.includes(user.role)) router.replace("/chat");
  }, [user, loading, error, roles, router, pathname]);

  if (error && !user) {
    return (
      <div className="flex min-h-screen items-center justify-center p-6">
        <Alert tone="error" title="Connection problem" className="max-w-md">
          {error} Please check your connection and try again.
          <div className="mt-3">
            <Button size="sm" onClick={() => refresh()}>
              Try again
            </Button>
          </div>
        </Alert>
      </div>
    );
  }
  if (loading || !user || (roles && !roles.includes(user.role))) return <FullPageSpinner />;
  return <>{children}</>;
}
