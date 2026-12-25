import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { FlatList, View } from "react-native";
import { api, sar, STATUS } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, Card, Chip, ErrorText, Loading, T, Title } from "../../components/ui";

type Stats = { new: number; confirmed: number; in_progress: number; delivered: number; sales: number;
  commission: number; points_payouts_from_terbas: number; net: number };
type Row = { id: number; title: string; status: string; total: number; car: string; created_at: string };

export default function PartnerHome() {
  const { partner, signOut } = useAuth();
  const [stats, setStats] = useState<Stats | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [filter, setFilter] = useState<string>("open");
  const [rejecting, setRejecting] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const reload = () => { api<Stats>("/partner/stats").then(setStats); api<Row[]>("/orders").then(setRows); };
  const act = async (fn: () => Promise<unknown>) => { setErr(null); try { await fn(); reload(); } catch (e: any) { setErr(e.message); } };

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
          <ErrorText msg={err} />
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
          {item.status === "pending_confirm" && (rejecting === item.id ? (
            <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
              {["مشغولين هالأيام", "ما نسوي هالخدمة لهالسيارة", "القطعة مو متوفرة", "السعر تغير"].map((r) => (
                <Chip key={r} label={r} onPress={() => act(async () => { await api(`/orders/${item.id}/cancel`, { body: { reason: r } }); setRejecting(null); })} />
              ))}
              <Chip label="رجوع" onPress={() => setRejecting(null)} />
            </View>
          ) : (
            <View style={{ flexDirection: "row-reverse" }}>
              <Button title="قبول" onPress={() => act(() => api(`/orders/${item.id}/confirm`, { body: {} }))} />
              <Button kind="ghost" title="رفض" onPress={() => setRejecting(item.id)} />
            </View>
          ))}
        </Card>
      )} />
  );
}
