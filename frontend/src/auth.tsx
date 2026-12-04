import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, getToken, setToken } from "./api";
import type { User } from "./types";

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (u: string, p: string) => Promise<void>;
  logout: () => void;
}

const Ctx = createContext<AuthCtx>(null as unknown as AuthCtx);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      if (getToken()) {
        try { const me = await api.me(); setUser(me); }
        catch { setToken(null); }
      }
      setLoading(false);
    })();
  }, []);

  const login = async (u: string, p: string) => {
    const r = await api.login(u, p);
    setToken(r.token);
    setUser(r.user);
  };
  const logout = () => { setToken(null); setUser(null); };

  return <Ctx.Provider value={{ user, loading, login, logout }}>{children}</Ctx.Provider>;
}

export const can = (role: string | undefined, perm: string): boolean => {
  const map: Record<string, string[]> = {
    admin: ["read", "approve", "execute", "verify", "close", "seed", "reset", "reject", "configure"],
    sre: ["read", "approve", "execute", "verify", "close", "seed", "reject"],
    viewer: ["read"],
  };
  return (map[role ?? ""] ?? []).includes(perm);
};
