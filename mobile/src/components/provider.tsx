import { View } from "react-native";
import { Stars, T } from "./ui";

export type Provider = { code: string; area: string; google_rating: number | null; app_rating: number | null;
  reviews: number; warranty_honored_pct: number | null; commitment_pct?: number | null };
export function ProviderLine({ p }: { p: Provider }) {
  return (
    <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
      <T muted>{p.code} · {p.area}</T>
      <T muted>قوقل <Stars value={p.google_rating} />  ترباس <Stars value={p.app_rating} /> ({p.reviews})
        {p.commitment_pct != null ? ` · التزام ${p.commitment_pct}%` : ""}</T>
    </View>
  );
}

