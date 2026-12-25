import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, loadSession, saveSession, setSignedOutHandler, type Role } from "./api";
import { registerForPush } from "./push";

export type Me = {
  id: number; name: string; phone: string; points: number; tier: string; tier_name: string;
  annual_spend: number; has_car: boolean; next_at: number | null; bonus: number;
  suspended_until?: string | null; no_shows?: number; wallet?: number;
  company?: { id: number; name: string; role: "manager" | "member"; billing: string } | null;
};
export type PartnerMe = { id: number; code: string; name: string; kind: string; area_id: number;
  google_rating: number | null; app_rating: number | null; reviews: number };

type Ctx = {
  ready: boolean; role: Role; me: Me | null; partner: PartnerMe | null;
  areaId: number | null; setAreaId: (id: number) => void;
  refresh: () => Promise<void>; signIn: (token: string, role: Role) => Promise<void>; signOut: () => Promise<void>;
};

const AuthCtx = createContext<Ctx>(null as unknown as Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [role, setRole] = useState<Role>("customer");
  const [me, setMe] = useState<Me | null>(null);
  const [partner, setPartner] = useState<PartnerMe | null>(null);
  const [areaId, setAreaId] = useState<number | null>(null);

  const load = useCallback(async (r: Role) => {
    try {
      if (r === "partner") { setPartner(await api<PartnerMe>("/partner/me")); setMe(null); }
      else { setMe(await api<Me>("/me")); setPartner(null); }
    } catch {
      setMe(null); setPartner(null);
    }
  }, []);

  useEffect(() => {
    setSignedOutHandler(() => { setMe(null); setPartner(null); });
    (async () => {
      const s = await loadSession();
      setRole(s.role);
      if (s.token) { await load(s.role); registerForPush(); }
      setReady(true);
    })();
  }, [load]);

  const signIn = async (t: string, r: Role) => {
    await saveSession(t, r);
    setRole(r);
    await load(r);
    registerForPush();
  };
  const signOut = async () => {
    try { await api("/auth/logout", { method: "POST" }); } catch {}
    await saveSession(null);
    setMe(null); setPartner(null);
  };

  return (
    <AuthCtx.Provider value={{ ready, role, me, partner, areaId, setAreaId, refresh: () => load(role), signIn, signOut }}>
      {children}
    </AuthCtx.Provider>
  );
}

export const useAuth = () => useContext(AuthCtx);
