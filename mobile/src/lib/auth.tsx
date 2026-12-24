import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, loadToken, saveToken, setSignedOutHandler } from "./api";

export type Me = {
  id: number; name: string; phone: string; points: number; tier: string; tier_name: string;
  annual_spend: number; has_car: boolean; next_at: number | null; bonus: number;
};

type Ctx = {
  ready: boolean; me: Me | null; areaId: number | null; setAreaId: (id: number) => void;
  refresh: () => Promise<void>; signIn: (token: string) => Promise<void>; signOut: () => Promise<void>;
};

const AuthCtx = createContext<Ctx>(null as unknown as Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [me, setMe] = useState<Me | null>(null);
  const [areaId, setAreaId] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      setMe(await api<Me>("/me"));
    } catch {
      setMe(null);
    }
  }, []);

  useEffect(() => {
    setSignedOutHandler(() => setMe(null));
    (async () => {
      if (await loadToken()) await refresh();
      setReady(true);
    })();
  }, [refresh]);

  const signIn = async (t: string) => {
    await saveToken(t);
    await refresh();
  };
  const signOut = async () => {
    try { await api("/auth/logout", { method: "POST" }); } catch {}
    await saveToken(null);
    setMe(null);
  };

  return <AuthCtx.Provider value={{ ready, me, areaId, setAreaId, refresh, signIn, signOut }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
