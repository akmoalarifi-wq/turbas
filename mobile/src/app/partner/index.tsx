import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { FlatList, View } from "react-native";
import { api, sar, STATUS } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, Card, Chip, Loading, T, Title } from "../../components/ui";

type Stats = { new: number; confirmed: number; in_progress: number; delivered: number; sales: number;
  commission: number; points_payouts_from_terbas: number; net: number };
type Row = { id: number; title: string; status: string; total: number; car: string; created_at: string };

export default function PartnerHome() {
  const { partner, signOut } = useAuth();
  const [stats, setStats] = useState<Stats | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [filter, setFilter] = useState<string>("open");

  useFocusEffect(useCallback(() => {
    api<Stats>("/partner/stats").then(setStats);
    api<Row[]>("/orders").then(setRows);
  }, []));

  if (!stats || !partner) return <Loading />;
  const shown = rows.filter((r) => filter === "all" || (filter === "open" ? ["pending_confirm", "confirmed", "in_progress"].includes(r.status) : r.status === filter));
  return (
    <FlatList contentContainerStyle={{ padding: 16 }} data={shown} keyExtractor={(r) => String(r.id)}
      ListHeaderComponent={
        <>
          <Title>{partner.name} · {partner.code}</Title>
          <Card>
            <T>طلبات جديدة {stats.new} · مؤكدة {stats.confirmed} · قيد التنفيذ {stats.in_progress}</T>
            <T muted>المبيعات {sar(stats.sales)} · العمولة {sar(stats.commission)} · صافي لك {sar(stats.net)}</T>
            <T muted>تقييمك بترباس {partner.app_rating ?? "—"} ({partner.reviews}) · قوقل {partner.google_rating ?? "—"}</T>
          </Card>
          <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
            <Button kind="ghost" title={partner.kind === "workshop" ? "أسعار خدماتي" : "منتجاتي"}
              onPress={() => router.push(partner.kind === "workshop" ? "/partner/offers" : "/partner/products")} />
          </View>
          <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
            {[["open", "المفتوحة"], ["delivered", "المسلّمة"], ["cancelled", "الملغية"], ["all", "الكل"]].map(([k, v]) =>
              <Chip key={k} label={v} on={filter === k} onPress={() => setFilter(k)} />)}
          </View>
        </>
      }
      ListEmptyComponent={<T muted>ما فيه طلبات هنا</T>}
      ListFooterComponent={<Button kind="ghost" title="تسجيل خروج" onPress={async () => { await signOut(); router.replace("/login"); }} />}
      renderItem={({ item }) => (
        <Card onPress={() => router.push({ pathname: "/order/[id]", params: { id: item.id } })}>
          <T bold>#{item.id} · {item.title}</T>
          <T muted>{STATUS[item.status] ?? item.status} · {sar(item.total)} · {item.car}</T>
        </Card>
      )} />
  );
}
